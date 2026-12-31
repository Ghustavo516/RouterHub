"""AX2 wireless settings using the payload assembled by its original administration UI."""

import base64

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.administration import validate_settings
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.huawei.controls import _control
from bridge.infraestructure.adapters.routers.huawei.protocol import _connect

GUIDE = "/api/ntwk/WlanGuideBasic?type=notshowpassall"


def encrypt_preserved_key(value, public):
    # Interoperates with the router's RSAKey.encryptOAEP(base64(value)) implementation.
    try:
        key = rsa.RSAPublicNumbers(int(public["EncpubkeyE"], 16), int(public["EncpubkeyN"], 16)).public_key()
        if key.key_size != 2048 or not isinstance(value, str):
            raise ValueError()
        encoded = base64.b64encode(value.encode())
        return "".join(
            key.encrypt(
                encoded[i : i + 214], padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None)
            ).hex()
            for i in range(0, len(encoded), 214)
        )
    except (ValueError, KeyError, TypeError):
        raise RouterProtocolError("Chave de configuração Huawei inválida.") from None


def _radios(guide):
    radios = guide.get("WifiConfig") if isinstance(guide, dict) else None
    if not isinstance(radios, list) or len(radios) != 2 or not all(isinstance(item, dict) for item in radios):
        raise RouterCapabilityError("O firmware não fornece os dois rádios esperados.")
    return radios


def snapshot(router):
    def read(request, csrf):
        radios = _radios(request(GUIDE))
        result = {"dhcp": None}
        try:
            server = request("/api/ntwk/lan_server")
            lan = request("/api/ntwk/lan")
            if isinstance(server, dict) and isinstance(lan, dict):
                lease = server.get("DHCPLeaseTime")
                result["dhcp"] = {
                    "enabled": server.get("ServerEnable"),
                    "start": server.get("MinIP"),
                    "end": server.get("MaxIP"),
                    "gateway": lan.get("FristIP"),
                    "lease_minutes": lease // 60 if type(lease) is int else None,
                    "dns_primary": server.get("DNSServerone"),
                    "dns_secondary": server.get("DNSServertwo"),
                }
        except RouterProtocolError:
            pass
        guests = request("/api/ntwk/guest_network?type=notshowpassall")
        if isinstance(guests, list) and len(guests) == 2:
            result["guest"] = {
                "enabled": any(item.get("EnableFrequency") is True for item in guests if isinstance(item, dict)),
                "ssid": guests[0].get("WifiSsid") if isinstance(guests[0], dict) else None,
            }
        for name, radio in zip(("wifi_2g", "wifi_5g"), radios, strict=True):
            wifi = {
                "ssid": radio.get("WifiSsid"),
                "enabled": "on" if radio.get("WifiSsidEnable") else "off",
                "hidden": "on" if radio.get("WifiHideBroadcast") else "off",
                "security": "WPA2-PSK/AES"
                if radio.get("BeaconType") == "11i" and radio.get("WpaEncryptionMode") == "AES"
                else radio.get("BeaconType"),
            }
            width = radio.get("X_Wlan11NBWControl")
            if width in {"20", "40", "80", "20_40", "20_40_80"}:
                wifi["width"] = "auto" if "_" in width else width
            channel = radio.get("Channel")
            if type(channel) is int and channel >= 0:
                wifi["channel"] = "auto" if channel == 0 else str(channel)
            result[name] = wifi
        return result

    with RouterHttpClient(router) as client:
        return _connect(client, router.username, router.password, action=read)


def configure(router, parameters, both=False):
    validate_settings("configure_wifi", parameters)
    requested = parameters["settings"]
    if set(requested) - {"ssid", "enabled", "hidden", "width"}:
        raise RouterCapabilityError("Canal manual ou potência não implementados neste conector AX2.")

    def operation(request, csrf):
        guide = request(GUIDE)
        radios = _radios(guide)
        index = 0 if parameters["band"] == "2g" else 1
        target = radios[index]
        if (
            not both
            and guide.get("DbhoEnable")
            and requested.get("ssid", target.get("WifiSsid")) != target.get("WifiSsid")
        ):
            raise RouterCapabilityError("O AX2 unifica os SSIDs; alteração individual de nome não será aplicada.")
        public = request("/api/system/encpubkey")
        configurations = []
        for radio in radios:
            required = {
                "ID",
                "WifiSsid",
                "WifiSsidEnable",
                "Channel",
                "WMMEnable",
                "X_Wlan11NBWControl",
                "WlanStandard",
                "X_Wlan11NGIControl",
                "BeaconType",
                "WpaEncryptionMode",
                "WpaPreSharedKey",
            }
            if not required <= set(radio):
                raise RouterCapabilityError("Configuração incompleta; a senha existente não pode ser preservada.")
            config = {
                "ID": radio["ID"],
                "ssid": radio["WifiSsid"],
                "ssidenable": radio["WifiSsidEnable"],
                "channel": radio["Channel"],
                "wmm": radio["WMMEnable"],
                "nbw": radio["X_Wlan11NBWControl"],
                "mode": radio["WlanStandard"],
                "ngi": radio["X_Wlan11NGIControl"],
                "advertisement": 0 if radio.get("WifiHideBroadcast") else 1,
                "beacontype": radio["BeaconType"],
                "wpaencmode": radio["WpaEncryptionMode"],
                "wpakey": encrypt_preserved_key(radio["WpaPreSharedKey"], public),
            }
            if config["beacontype"] == "None":
                config.update(beacontype="Basic", basicencmode="None")
            configurations.append(config)
        configurations[0]["notsetwebpassword"] = True
        updates = {}
        if "ssid" in requested:
            configurations[index]["ssid"] = requested["ssid"]
            if both:
                configurations[1 - index]["ssid"] = requested["ssid"]
            updates["WifiSsid"] = requested["ssid"]
        if "enabled" in requested:
            configurations[index]["ssidenable"] = requested["enabled"]
            updates["WifiSsidEnable"] = requested["enabled"]
        if "hidden" in requested:
            configurations[index]["advertisement"] = 0 if requested["hidden"] else 1
            updates["WifiHideBroadcast"] = requested["hidden"]
        if "width" in requested:
            width = requested["width"]
            width = ("20_40" if index == 0 else "20_40_80") if width == "auto" else width
            configurations[index]["nbw"] = width
            updates["X_Wlan11NBWControl"] = width
        payload = {
            "config2g": configurations[0],
            "config5g": configurations[1],
            "DbhoEnable": guide.get("DbhoEnable", False),
            "setGuestSsid": False,
        }
        response = request("/api/ntwk/WlanGuideBasic", {"data": payload, "action": "SendSettings", "csrf": csrf})
        if not isinstance(response, dict) or response.get("errcode") != 0:
            raise RouterProtocolError("O AX2 recusou a configuração Wi-Fi.")
        confirmed_radios = _radios(request(GUIDE))
        confirmed = confirmed_radios[index]
        if any(confirmed.get(key) != value for key, value in updates.items()):
            raise RouterProtocolError("A alteração Wi-Fi do AX2 não foi confirmada.")
        if both and confirmed_radios[1 - index].get("WifiSsid") != requested["ssid"]:
            raise RouterProtocolError("O nome da segunda banda não foi confirmado.")
        return {"confirmed": True, "section": "wifi_" + parameters["band"]}

    return _control(router, operation)

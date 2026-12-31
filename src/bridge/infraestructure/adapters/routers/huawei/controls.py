"""Optional AX2 controls. Never called by polling; activation requires explicit configuration."""

from collections.abc import Callable

from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.huawei.protocol import _connect


def _control(router: Router, operation: Callable) -> dict:
    if not router.controls_enabled:
        raise RouterCapabilityError("Controles desativados neste roteador.")
    with RouterHttpClient(router) as client:
        return _connect(client, router.username, router.password, action=operation)


def reboot(router):
    def operation(request, csrf):
        response = request("/api/service/reboot.cgi", {"csrf": csrf})
        if not isinstance(response, dict) or response.get("errcode", response.get("err")) != 0:
            raise RouterProtocolError("O AX2 não confirmou o recebimento da reinicialização.")
        return {"accepted": True, "message": "Reinicialização solicitada ao AX2; aguarde seu retorno."}

    return _control(router, operation)


def set_guest(router: Router, enabled: bool) -> dict:
    return configure_guest(router, {"enabled": enabled})


def configure_guest(router: Router, settings: dict) -> dict:
    """Update AX2 guest radios using the exact payload fields from its web UI."""

    def operation(request, csrf):
        from bridge.infraestructure.adapters.routers.huawei.settings import encrypt_preserved_key

        current = request("/api/ntwk/guest_network?type=notshowpassall")
        if not isinstance(current, list) or len(current) != 2:
            raise RouterCapabilityError("Configuração de convidados incompleta no AX2.")
        public = request("/api/system/encpubkey")
        if not isinstance(public, dict):
            raise RouterCapabilityError("Chave de configuração de convidados indisponível.")
        payload = {}
        for band, item in zip(("config2g", "config5g"), current, strict=True):
            if (
                not isinstance(item, dict)
                or not {"ID", "WifiSsid", "ValidTime", "SecOpt", "WpaPreSharedKey"} <= item.keys()
                or (item["SecOpt"] != "aes" and "password" not in settings)
                or ("password" not in settings and item["WpaPreSharedKey"] != "********")
                or not isinstance(item["ID"], str)
                or not isinstance(item["WifiSsid"], str)
            ):
                raise RouterCapabilityError("A senha ou o formato da rede de convidados não pode ser preservado.")
            password = settings.get("password", "********")
            payload[band] = {
                "ID": item["ID"],
                "WifiSsid": settings.get("ssid", item["WifiSsid"]),
                "ValidTime": item["ValidTime"],
                "SecOpt": "aes",
                "WpaPreSharedKey": encrypt_preserved_key(password, public),
                "Enable": settings.get("enabled", item.get("EnableFrequency") is True),
            }
        _post(request, "/api/ntwk/guest_network", payload, csrf)
        confirmed = request("/api/ntwk/guest_network?type=notshowpassall")
        if (
            not isinstance(confirmed, list)
            or len(confirmed) != 2
            or any(
                not isinstance(item, dict)
                or item.get("EnableFrequency") is not payload[band]["Enable"]
                or item.get("WifiSsid") != payload[band]["WifiSsid"]
                for band, item in zip(("config2g", "config5g"), confirmed, strict=True)
            )
        ):
            raise RouterProtocolError("A rede de convidados não foi confirmada pelo AX2.")
        return {"enabled": any(item["EnableFrequency"] is True for item in confirmed), "confirmed": True}

    return _control(router, operation)


def _post(request: Callable, path: str, data: dict, csrf: dict) -> None:
    response = request(path, {"data": data, "csrf": csrf})
    if not isinstance(response, dict) or response.get("errcode") != 0:
        code = response.get("errcode") if isinstance(response, dict) else "resposta inválida"
        raise RouterProtocolError(f"O roteador recusou a alteração (código {code}).")


def set_blocked(router: Router, mac: str, blocked: bool) -> dict:
    mac = mac.upper()

    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        filters = request("/api/ntwk/wlanfilterenhance")
        if not isinstance(hosts, list) or not isinstance(filters, list) or len(filters) < 2:
            raise RouterProtocolError("Este firmware não disponibiliza o filtro MAC esperado.")

        target = next(
            (item for item in hosts if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac), None
        )
        if target is None:
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")

        payload = {}
        for index, config in enumerate(filters[:2]):
            if (
                not isinstance(config, dict)
                or config.get("MACAddressControlEnabled") is not True
                or config.get("MacFilterPolicy") != 0
            ):
                raise RouterProtocolError("O filtro MAC deste roteador não está no modo de bloqueio compatível.")

            black = config.get("BMACAddresses")
            white = config.get("WMACAddresses")
            if not isinstance(black, list) or not isinstance(white, list):
                raise RouterProtocolError("O roteador retornou uma lista MAC inválida.")

            new_black = [item for item in black if str(item.get("MACAddress", "")).upper() != mac]
            new_white = [item for item in white if str(item.get("MACAddress", "")).upper() != mac]
            if blocked:
                new_black.append(
                    {
                        "HostName": str(target.get("ActualName") or target.get("HostName") or "Dispositivo"),
                        "MACAddress": mac,
                    }
                )
            else:
                new_white.append(
                    {
                        "HostName": str(target.get("ActualName") or target.get("HostName") or "Dispositivo"),
                        "MACAddress": mac,
                    }
                )

            updated = {key: value for key, value in config.items() if key not in ("BMACAddresses", "WMACAddresses")}
            updated["BMacFilters"] = new_black
            updated["WMacFilters"] = new_white
            payload["config2g" if index == 0 else "config5g"] = updated

        _post(request, "/api/ntwk/wlanfilterenhance", payload, csrf)
        confirmed = request("/api/ntwk/wlanfilterenhance")
        if (
            not isinstance(confirmed, list)
            or len(confirmed) < 2
            or any(
                any(str(item.get("MACAddress", "")).upper() == mac for item in config.get("BMACAddresses", []))
                != blocked
                for config in confirmed[:2]
                if isinstance(config, dict)
            )
        ):
            raise RouterProtocolError("A alteração não foi confirmada pelo roteador.")
        return {"blocked": blocked}

    return _control(router, operation)


def set_bandwidth(router: Router, mac: str, upload: int, download: int) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        if not isinstance(hosts, list):
            raise RouterProtocolError("A lista de dispositivos não está disponível.")
        target = next(
            (
                item
                for item in hosts
                if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac.upper()
            ),
            None,
        )
        if target is None:
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")
        updated = dict(target)
        updated["DeviceMaxUpLoadRate"] = upload
        updated["DeviceMaxDownLoadRate"] = download
        updated["DeviceDownRateEnable"] = bool(upload or download)
        _post(request, "/api/app/qosclass_host", updated, csrf)
        confirmed = request("/api/system/HostInfo")
        match = (
            next((item for item in confirmed if isinstance(item, dict) and item.get("ID") == target.get("ID")), None)
            if isinstance(confirmed, list)
            else None
        )
        if (
            not match
            or int(match.get("DeviceMaxUpLoadRate") or 0) != upload
            or int(match.get("DeviceMaxDownLoadRate") or 0) != download
            or bool(match.get("DeviceDownRateEnable")) != bool(upload or download)
        ):
            raise RouterProtocolError("O limite de velocidade não foi confirmado pelo roteador.")
        return {"uploadKbps": upload, "downloadKbps": download, "enabled": bool(upload or download)}

    return _control(router, operation)


def rename_device(router: Router, mac: str, name: str) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        if not isinstance(hosts, list):
            raise RouterProtocolError("A lista de dispositivos não está disponível.")
        target = next(
            (
                item
                for item in hosts
                if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac.upper()
            ),
            None,
        )
        if not target or not target.get("ID"):
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")
        _post(
            request,
            "/api/system/changedevicename",
            {"action": "update", "data": [{"ActualName": name, "ID": target["ID"]}]},
            csrf,
        )
        confirmed = request("/api/system/HostInfo")
        if not isinstance(confirmed, list) or not any(
            isinstance(item, dict) and item.get("ID") == target["ID"] and item.get("ActualName") == name
            for item in confirmed
        ):
            raise RouterProtocolError("O novo nome não foi confirmado pelo roteador.")
        return {"name": name}

    return _control(router, operation)


def change_reservation(router: Router, mac: str, ip: str | None, action: str) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        existing = request("/api/ntwk/lan_ipaddressreserve")
        if not isinstance(existing, list):
            raise RouterProtocolError("O servidor DHCP não retornou as reservas.")
        current = next(
            (
                item
                for item in existing
                if isinstance(item, dict) and str(item.get("Chaddr", "")).upper() == mac.upper()
            ),
            None,
        )
        if action == "create" and current:
            raise RouterProtocolError("Este MAC já tem uma reserva neste roteador.")
        if action != "create" and not current:
            raise RouterProtocolError("Reserva não encontrada neste roteador.")
        if action != "delete" and any(
            isinstance(item, dict) and item.get("Yiaddr") == ip and item is not current for item in existing
        ):
            raise RouterProtocolError("Este IP já está reservado no roteador.")
        data = dict(current) if current else {"ID": "", "Enable": True, "Chaddr": mac.upper(), "Yiaddr": ""}
        if ip is not None:
            data["Yiaddr"] = ip
        _post(request, "/api/ntwk/lan_ipaddressreserve", {"data": data, "action": action}, csrf)
        confirmed = request("/api/ntwk/lan_ipaddressreserve")
        found = (
            next(
                (
                    item
                    for item in confirmed
                    if isinstance(item, dict) and str(item.get("Chaddr", "")).upper() == mac.upper()
                ),
                None,
            )
            if isinstance(confirmed, list)
            else None
        )
        if (action == "delete" and found) or (action != "delete" and (not found or found.get("Yiaddr") != ip)):
            raise RouterProtocolError("A reserva não foi confirmada pelo roteador.")
        return {"mac": mac.upper(), "ip": ip, "action": action}

    return _control(router, operation)

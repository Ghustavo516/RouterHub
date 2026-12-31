import re

from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.administration import validate_settings
from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_protocol import parse_response


class WR849NSettings:
    def __init__(self, session, client):
        self.session, self.client = session, client

    def radio(self):
        radios = self.session.read("LAN_WLAN", include_stack=True)
        radio = next((item for item in radios if item.get("X_TP_Band") in {"2.4GHz", "2.4G"}), None)
        if radio is None and len(radios) == 1:
            radio = radios[0]
        if not radio:
            raise RouterCapabilityError("Rádio Wi-Fi não identificado no firmware.")
        return radio

    @staticmethod
    def field(radio, name):
        return next((value for key, value in radio.items() if key.lower() == name.lower()), None)

    def snapshot(self):
        radio = self.radio()
        wifi = {}
        for source, target in (
            ("SSID", "ssid"),
            ("Enable", "enabled"),
            ("Channel", "channel"),
            ("SSIDAdvertisementEnabled", "hidden"),
        ):
            value = self.field(radio, source)
            if value is not None:
                wifi[target] = ("on" if value == "1" else "off") if target == "enabled" else value
                if target == "hidden":
                    wifi[target] = "off" if value == "1" else "on"
        if self.field(radio, "AutoChannelEnable") == "1":
            wifi["channel"] = "auto"
        width = self.field(radio, "X_TP_Bandwidth")
        if width in {"Auto", "20M", "40M"}:
            wifi["width"] = {"Auto": "auto", "20M": "20", "40M": "40"}[width]
        return {"wifi_2g": wifi, "wifi_5g": None, "dhcp": None}

    def configure(self, parameters):
        validate_settings("configure_wifi", parameters)
        if parameters["band"] != "2g" or "power" in parameters["settings"]:
            raise RouterCapabilityError("Banda ou potência não suportada neste conector WR849N.")
        radio = self.radio()
        requested = parameters["settings"]
        updates = {}
        for key, value in requested.items():
            if key == "ssid":
                updates["SSID"] = value
            elif key == "enabled":
                updates["Enable"] = "1" if value else "0"
            elif key == "hidden":
                updates["SSIDAdvertisementEnabled"] = "0" if value else "1"
            elif key == "channel":
                updates["AutoChannelEnable"] = "1" if value == "auto" else "0"
                if value != "auto":
                    permitted = self.field(radio, "PossibleChannels") or ""
                    channels = set()
                    for part in permitted.split(","):
                        if re.fullmatch(r"\d+", part.strip()):
                            channels.add(int(part))
                        elif re.fullmatch(r"\d+-\d+", part.strip()):
                            start, end = map(int, part.split("-"))
                            if 1 <= start <= end <= 14:
                                channels.update(range(start, end + 1))
                    if value not in channels:
                        raise RouterCapabilityError("O firmware não anunciou este canal como permitido.")
                    updates["Channel"] = str(value)
            elif key == "width":
                updates["X_TP_Bandwidth"] = {"auto": "Auto", "20": "20M", "40": "40M"}[value]
        if any(self.field(radio, key) is None for key in updates):
            raise RouterCapabilityError("Um campo solicitado não está disponível neste firmware.")
        parse_response(self.client.write_cgi(radio["_stack"], updates))
        confirmed = self.radio()
        if any(self.field(confirmed, key) != value for key, value in updates.items()):
            raise RouterProtocolError("A alteração não foi confirmada pelo WR849N.")
        return {"confirmed": True, "section": "wifi_2g"}

"""Endpoints and field names verified against this firmware's own administration pages."""

from ipaddress import IPv4Address, IPv4Network

from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.administration import validate_settings

SECTIONS = {
    "wifi_2g": "/admin/wireless?form=wireless_2g",
    "wifi_5g": "/admin/wireless?form=wireless_5g",
    "dhcp": "/admin/dhcps?form=setting",
    "lan": "/admin/network?form=lan_ipv4",
    "region": "/admin/wireless?form=region",
}
WIFI_MAP = {
    "ssid": "ssid",
    "enabled": "enable",
    "hidden": "hidden",
    "channel": "channel",
    "width": "htmode",
    "power": "txpower",
}
DHCP_MAP = {
    "enabled": "enable",
    "start": "ipaddr_start",
    "end": "ipaddr_end",
    "lease_minutes": "leasetime",
    "gateway": "gateway",
    "dns_primary": "pri_dns",
    "dns_secondary": "snd_dns",
}
WIFI_PRESERVE = {
    "enable",
    "ssid",
    "hidden",
    "encryption",
    "psk_version",
    "psk_cipher",
    "psk_key",
    "wpa_version",
    "wpa_cipher",
    "server",
    "port",
    "wpa_key",
    "wep_mode",
    "wep_select",
    "hwmode",
    "htmode",
    "channel",
    "txpower",
    *(f"wep_{name}{index}" for name in ("format", "type", "key") for index in range(1, 5)),
}
WRITE_FIELDS = {
    SECTIONS["wifi_2g"]: WIFI_PRESERVE,
    SECTIONS["wifi_5g"]: WIFI_PRESERVE,
    SECTIONS["dhcp"]: set(DHCP_MAP.values()),
}


class C60Settings:
    def __init__(self, session):
        self.session = session

    def read(self, section):
        result = self.session._encrypted(SECTIONS[section], {"operation": "read"})
        if result.get("success") is not True or not isinstance(result.get("data"), dict):
            raise RouterCapabilityError("Esta seção não está disponível neste firmware/modo de operação.")
        return result["data"]

    def snapshot(self):
        sections = {}
        for name in ("wifi_2g", "wifi_5g", "dhcp"):
            try:
                raw = self.read(name)
                mapping = WIFI_MAP if name.startswith("wifi_") else DHCP_MAP
                # Whitelist projection: passwords and firmware metadata never leave this adapter.
                sections[name] = {key: raw[field] for key, field in mapping.items() if field in raw}
                if name.startswith("wifi_") and raw.get("current_channel"):
                    sections[name]["channel"] = raw["current_channel"]
                if name.startswith("wifi_"):
                    sections[name]["security"] = (
                        "WPA2-PSK/" + str(raw.get("psk_cipher", "")).upper()
                        if raw.get("encryption") == "psk" and raw.get("psk_version") == "rsn" and raw.get("psk_cipher")
                        else raw.get("encryption")
                    )
            except (RouterCapabilityError, RouterProtocolError):
                sections[name] = None
        try:
            guest = self.session.read_guest()
            if isinstance(guest, dict):
                sections["guest"] = {
                    "enabled": guest.get("guest_2g_enable") == "on" or guest.get("guest_5g_enable") == "on",
                    "ssid": guest.get("guest_2g_ssid"),
                }
        except (RouterCapabilityError, RouterProtocolError):
            pass
        return sections

    def configure(self, action, parameters):
        if not getattr(self.session, "_controls_enabled", False):
            raise RouterCapabilityError("Controles desativados neste roteador.")
        validate_settings(action, parameters)
        section = "wifi_" + parameters["band"] if action == "configure_wifi" else "dhcp"
        mapping = WIFI_MAP if section.startswith("wifi_") else DHCP_MAP
        current = self.read(section)
        requested = parameters["settings"]
        if any(mapping[key] not in current for key in requested):
            raise RouterCapabilityError("O firmware não fornece um dos campos solicitados.")
        updates = {
            mapping[key]: ("on" if value else "off") if type(value) is bool else str(value)
            for key, value in requested.items()
        }
        fields = {key: value for key, value in current.items() if key in WRITE_FIELDS[SECTIONS[section]]}
        fields.update(updates)
        if section.startswith("wifi_"):
            # Avoid writing back masked credentials that might replace the actual wireless password.
            for key in ("psk_key", "wpa_key", *(f"wep_key{i}" for i in range(1, 5))):
                value = fields.get(key)
                if isinstance(value, str) and value and set(value) <= {"*", "•"}:
                    raise RouterCapabilityError("O firmware mascara as credenciais; alteração segura indisponível.")
            if "channel" in requested or "width" in requested:
                region = self.read("region").get("capability", {})
                band = parameters["band"]
                for key, list_name in (("channel", "channel_"), ("width", "htmode_")):
                    value = requested.get(key, "auto")
                    choices = region.get(list_name + band)
                    if value != "auto" and (
                        not isinstance(choices, list) or str(value) not in {str(choice) for choice in choices}
                    ):
                        raise RouterCapabilityError("A região não permite o canal ou largura solicitados.")
        else:
            lan = self.read("lan")
            try:
                address = IPv4Address(lan["ipaddr"])
                mask = lan.get("netmask") or (
                    lan.get("custom_value") if lan.get("mask_type") == "custom" else lan.get("mask_type")
                )
                network = IPv4Network(f"{address}/{mask}", strict=False)
                start, end = IPv4Address(fields["ipaddr_start"]), IPv4Address(fields["ipaddr_end"])
                if (
                    start > end
                    or any(
                        ip not in network or ip in (network.network_address, network.broadcast_address)
                        for ip in (start, end)
                    )
                    or start <= address <= end
                ):
                    raise ValueError()
                gateway = fields.get("gateway")
                if gateway and IPv4Address(gateway) not in network:
                    raise ValueError()
            except (KeyError, ValueError, TypeError):
                raise RouterCapabilityError("Faixa DHCP incompatível com a rede LAN atual.") from None
        result = self.session._encrypted(SECTIONS[section], {"operation": "write", **fields})
        if result.get("success") is not True:
            raise RouterProtocolError("O roteador recusou a configuração.")
        confirmed = self.read(section)
        if any(str(confirmed.get(key)) != value for key, value in updates.items()):
            raise RouterProtocolError("A alteração não foi confirmada na releitura.")
        return {"confirmed": True, "section": section}

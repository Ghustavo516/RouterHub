"""Strict administrative settings accepted independently of each transport."""

from ipaddress import IPv4Address

WIFI_FIELDS = {"ssid", "enabled", "hidden", "channel", "width", "power"}
DHCP_FIELDS = {"enabled", "start", "end", "lease_minutes", "gateway", "dns_primary", "dns_secondary"}


def validate_settings(action, parameters):
    if not isinstance(parameters, dict):
        raise ValueError("Parâmetros inválidos.")
    expected = {"band", "settings"} if action == "configure_wifi" else {"settings"}
    if set(parameters) != expected:
        raise ValueError("Campos de configuração inválidos.")
    settings = parameters["settings"]
    allowed = WIFI_FIELDS if action == "configure_wifi" else DHCP_FIELDS
    if not isinstance(settings, dict) or not settings or not set(settings) <= allowed:
        raise ValueError("Configuração vazia ou campo não permitido.")
    for key, value in settings.items():
        if key in {"enabled", "hidden"} and type(value) is not bool:
            raise ValueError("O estado deve ser booleano.")
    if action == "configure_wifi":
        band = parameters["band"]
        if band not in {"2g", "5g"}:
            raise ValueError("Banda não suportada.")
        ssid = settings.get("ssid")
        if ssid is not None and (
            not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or any(ord(c) < 32 for c in ssid)
        ):
            raise ValueError("SSID inválido.")
        if "channel" in settings:
            channel = settings["channel"]
            channels = range(1, 14) if band == "2g" else (*range(36, 145, 4), 149, 153, 157, 161, 165)
            if channel != "auto" and (type(channel) is not int or channel not in channels):
                raise ValueError("Canal inválido.")
        widths = {"auto", "20", "40"} if band == "2g" else {"auto", "20", "40", "80"}
        if "width" in settings and settings["width"] not in widths:
            raise ValueError("Largura de canal inválida.")
        if "power" in settings and settings["power"] not in {"low", "middle", "high"}:
            raise ValueError("Potência inválida.")
    else:
        for key in ("start", "end", "gateway", "dns_primary", "dns_secondary"):
            if key not in settings:
                continue
            value = settings[key]
            if key.startswith("dns_") and value == "":
                continue
            if not isinstance(value, str):
                raise ValueError("O endereço deve ser texto.")
            address = IPv4Address(value)
            if address.is_unspecified or address.is_multicast or address.is_loopback or int(address) == 0xFFFFFFFF:
                raise ValueError("Endereço IPv4 inválido.")
        if "start" in settings and "end" in settings and IPv4Address(settings["start"]) > IPv4Address(settings["end"]):
            raise ValueError("O início do DHCP deve ser menor ou igual ao fim.")
        if "lease_minutes" in settings:
            lease = settings["lease_minutes"]
            if type(lease) is not int or not 1 <= lease <= 2880:
                raise ValueError("A concessão DHCP deve ter entre 1 e 2880 minutos.")
    return parameters

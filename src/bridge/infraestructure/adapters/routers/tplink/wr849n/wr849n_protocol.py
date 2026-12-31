"""TL-WR849N read-only CGI protocol (ACT_GET=1 / ACT_GL=5)."""

import re

from bridge.domain.execeptions.router_error import RouterAuthenticationError, RouterProtocolError
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient

READS = {
    "IGD_DEV_INFO": (1, ("modelName", "upTime", "softwareVersion", "hardwareVersion")),
    "LAN_HOST_ENTRY": (5, ("MACAddress", "hostName", "IPAddress", "leaseTimeRemaining")),
    "LAN_WLAN": (
        5,
        (
            "SSID",
            "status",
            "BSSID",
            "Channel",
            "Enable",
            "X_TP_Band",
            "AutoChannelEnable",
            "SSIDAdvertisementEnabled",
            "PossibleChannels",
            "X_TP_Bandwidth",
        ),
    ),
    "WAN_IP_CONN": (5, ("externalIPAddress", "connectionStatus")),
}


class WR849NSession:
    def __init__(self, client: RouterHttpClient, router):
        self.client = client
        client.set_basic_cookie(router.username, router.password)
        page = client.get_text("/")
        if "function PCSubWin" in page or "mainFrame.htm" not in page:
            raise RouterAuthenticationError("TL-WR849N recusou o login.")

    def read(self, oid: str, include_stack: bool = False) -> tuple[dict[str, str], ...]:
        if oid not in READS:
            raise RouterProtocolError("Objeto CGI não permitido para leitura.")
        operation, attributes = READS[oid]
        body = f"[{oid}#0,0,0,0,0,0#0,0,0,0,0,0]0,{len(attributes)}\r\n"
        body += "".join(attribute + "\r\n" for attribute in attributes)
        text = self.client.read_cgi(operation, body)
        return parse_response(text, include_stack=include_stack)


def parse_response(text: str, include_stack: bool = False) -> tuple[dict[str, str], ...]:
    records = []
    current = None
    success = False
    for line in text.splitlines():
        if line.startswith("[error]"):
            if line != "[error]0":
                raise RouterProtocolError("TL-WR849N recusou a consulta CGI.")
            success = True
        elif re.fullmatch(r"\[[0-9,]+\]0", line):
            current = {"_stack": line[1 : line.index("]")]} if include_stack else {}
            records.append(current)
        elif "=" in line and current is not None:
            key, value = line.split("=", 1)
            current[key] = value
        elif line.strip():
            raise RouterProtocolError("Resposta CGI inválida.")
    if not success:
        raise RouterProtocolError("Resposta CGI incompleta.")
    return tuple(records)

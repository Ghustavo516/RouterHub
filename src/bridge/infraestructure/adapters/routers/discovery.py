"""Find local UPnP Internet gateways without authenticating or changing their configuration."""

import ipaddress
import socket
import time
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx

SEARCH = (
    b"M-SEARCH * HTTP/1.1\r\n"
    b"HOST: 239.255.255.250:1900\r\n"
    b'MAN: "ssdp:discover"\r\n'
    b"MX: 1\r\n"
    b"ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n"
)


def discover_routers(timeout=2):
    locations = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.settimeout(timeout)
            sock.sendto(SEARCH, ("239.255.255.250", 1900))
            igd_v2 = SEARCH.replace(b"InternetGatewayDevice:1", b"InternetGatewayDevice:2")
            sock.sendto(igd_v2, ("239.255.255.250", 1900))
            deadline = time.monotonic() + timeout
            while len(locations) < 32:
                try:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    sock.settimeout(remaining)
                    payload, source = sock.recvfrom(8192)
                except TimeoutError:
                    break
                headers = {}
                for line in payload.decode("latin-1", errors="ignore").splitlines():
                    if ":" in line:
                        key, value = line.split(":", 1)
                        headers[key.strip().lower()] = value.strip()
                location = headers.get("location")
                if location:
                    locations[source[0]] = location
    except OSError:
        return ()

    candidates = []
    for host, location in locations.items():
        parsed = urlparse(location)
        try:
            local = ipaddress.ip_address(host)
            if not (local.is_private or local.is_link_local) or parsed.hostname != host or parsed.scheme != "http":
                continue
            response = httpx.get(location, timeout=2, follow_redirects=False)
            response.raise_for_status()
            if len(response.content) > 65536:
                continue
            root = ElementTree.fromstring(response.content)
        except (ValueError, httpx.HTTPError, ElementTree.ParseError):
            continue
        model = root.findtext(".//{*}modelName") or "Desconhecido"
        device_type = root.findtext(".//{*}deviceType") or ""
        if "InternetGatewayDevice" not in device_type:
            continue
        manufacturer = root.findtext(".//{*}manufacturer") or ""
        vendor = manufacturer.lower()
        brand = (
            "huawei"
            if "huawei" in vendor
            else "tp_link"
            if "tp-link" in vendor
            else "mikrotik"
            if "mikrotik" in vendor
            else "openwrt"
            if "openwrt" in vendor
            else "generic"
        )
        candidates.append({"host": host, "brand": brand, "model": model[:80]})
    return tuple(sorted(candidates, key=lambda item: item["host"]))

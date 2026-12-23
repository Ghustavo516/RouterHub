"""Huawei service: firmware protocols and capability checks live behind one brand API.

The current protocol adapter supports SCRAM and the AX2 style endpoints. Other
Huawei firmware families can be added here without changing the shared panel.
"""

from app.services import huawei_ax2


def connect(host: str, username: str, password: str) -> dict:
    return normalize(huawei_ax2.connect(host, username, password))


def normalize(result: dict) -> dict:
    """Convert this firmware's response to the shared router telemetry contract."""
    info = result.get("device") if isinstance(result.get("device"), dict) else {}
    wan = result.get("wan") if isinstance(result.get("wan"), dict) else {}
    count = result.get("device_count") if isinstance(result.get("device_count"), dict) else {}
    wifi = result.get("wifi") if isinstance(result.get("wifi"), dict) else {}
    configs = wifi.get("WifiConfig") if isinstance(wifi.get("WifiConfig"), list) else []
    guests = result.get("guest") if isinstance(result.get("guest"), list) else []
    hosts = result.get("host_info") if isinstance(result.get("host_info"), list) else []
    connected = []
    for item in hosts:
        if not isinstance(item, dict) or item.get("Active") is not True:
            continue
        connected.append({
            "name": str(item.get("ActualName") or item.get("HostName") or "Dispositivo"),
            "ip": str(item.get("IPAddress") or ""),
            "mac": str(item.get("MACAddress") or ""),
            "medium": "Wi-Fi" if item.get("WlanActive") is True else "Rede local",
            "uploadLimitKbps": item.get("DeviceMaxUpLoadRate") or 0,
            "downloadLimitKbps": item.get("DeviceMaxDownLoadRate") or 0,
            "bandwidthLimited": item.get("DeviceDownRateEnable") is True,
        })
    ssids = [str(item.get("WifiSsid")) for item in configs if isinstance(item, dict) and item.get("WifiEnable") is True and item.get("WifiSsid")]
    uptime_seconds = info.get("UpTime") if isinstance(info.get("UpTime"), int) else None
    uptime = f"{uptime_seconds // 86400}d {(uptime_seconds % 86400) // 3600}h" if uptime_seconds is not None else "—"
    client_count = count.get("ActiveDeviceNumbers")
    if not isinstance(client_count, int) or client_count < 0:
        client_count = len(connected) if hosts else None
    raw_reservations = result.get("reservations") if isinstance(result.get("reservations"), list) else []
    names_by_mac = {item.get("MACAddress", "").upper(): item.get("ActualName") or item.get("HostName")
                    for item in hosts if isinstance(item, dict) and isinstance(item.get("MACAddress"), str)}
    reservations = []
    filters = result.get("filters") if isinstance(result.get("filters"), list) else []
    blocked_macs = {str(item.get("MACAddress", "")).upper()
                    for config in filters if isinstance(config, dict)
                    for item in config.get("BMACAddresses", []) if isinstance(item, dict)}
    for item in raw_reservations:
        if not isinstance(item, dict) or not item.get("Chaddr") or not item.get("Yiaddr"):
            continue
        mac = str(item["Chaddr"])
        reservations.append({
            "name": str(names_by_mac.get(mac.upper()) or "Dispositivo reservado"),
            "mac": mac,
            "ip": str(item["Yiaddr"]),
            "enabled": item.get("Enable") is True,
        })
    capabilities = []
    if isinstance(result.get("host_info"), list):
        capabilities += ["Leitura de clientes", "Renomeação de clientes", "Limite de velocidade"]
    if isinstance(result.get("wifi"), dict):
        capabilities.append("Leitura de Wi-Fi")
    if isinstance(result.get("wan"), dict):
        capabilities.append("Leitura de WAN")
    if isinstance(result.get("reservations"), list):
        capabilities += ["Leitura de reservas de IP", "Reservas de IP"]
    if len(filters) >= 2 and all(isinstance(item, dict) and item.get("MACAddressControlEnabled") is True and item.get("MacFilterPolicy") == 0 for item in filters[:2]):
        capabilities.append("Bloqueio de clientes")
    return {
        "clients": client_count,
        "cpu": None,
        "memory": None,
        "uptime": uptime,
        "wanIp": str(wan.get("IPv4Addr") or "—"),
        "wifiNetworks": ssids,
        "guestEnabled": any(isinstance(item, dict) and item.get("EnableFrequency") is True for item in guests),
        "devices": connected,
        "blockedMacs": sorted(blocked_macs),
        "reservations": reservations,
        "capabilities": capabilities,
    }


def set_blocked(host: str, username: str, password: str, mac: str, blocked: bool) -> dict:
    return huawei_ax2.set_blocked(host, username, password, mac, blocked)


def rename_device(host: str, username: str, password: str, mac: str, name: str) -> dict:
    return huawei_ax2.rename_device(host, username, password, mac, name)


def set_bandwidth(host: str, username: str, password: str, mac: str, upload: int, download: int) -> dict:
    return huawei_ax2.set_bandwidth(host, username, password, mac, upload, download)


def change_reservation(host: str, username: str, password: str, mac: str, ip: str | None, action: str) -> dict:
    return huawei_ax2.change_reservation(host, username, password, mac, ip, action)

"""Documented management APIs. These adapters require their APIs and permissions to be enabled already."""

import re
from datetime import UTC, datetime

from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient


def uptime_seconds(value):
    if type(value) is int:
        return value
    text = str(value)
    factors = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}
    groups = re.findall(r"(\d+)([wdhms])", text)
    if groups and "".join(number + unit for number, unit in groups) == text:
        return sum(int(number) * factors[unit] for number, unit in groups)
    clock = re.fullmatch(r"(?:(\d+)d)?(\d+):(\d+):(\d+)", text)
    if clock:
        days, hours, minutes, seconds = clock.groups()
        return int(days or 0) * 86400 + int(hours) * 3600 + int(minutes) * 60 + int(seconds)
    raise RouterProtocolError("Formato de uptime não suportado.")


class MikroTikRestAdapter:
    def collect(self, router):
        with RouterHttpClient(router) as client:
            info = client.rest_get("/rest/system/resource", router.username, router.password)
            try:
                leases = client.rest_get("/rest/ip/dhcp-server/lease", router.username, router.password)
            except (RouterCapabilityError, RouterProtocolError):
                leases = None
        if not isinstance(info, dict):
            raise RouterProtocolError("A API RouterOS não retornou os recursos do sistema.")
        devices = {}
        if isinstance(leases, list):
            for entry in leases:
                if entry.get("status") != "bound":
                    continue
                device = NetworkDevice(
                    entry["mac-address"],
                    entry.get("host-name"),
                    entry.get("address"),
                    "dhcp_lease",
                )
                devices[device.mac_address] = device
        total, free = int(info["total-memory"]), int(info["free-memory"])
        metric = NetworkMetric(
            router.id,
            RouterStatus.ONLINE,
            datetime.now(UTC),
            uptime_seconds=uptime_seconds(info["uptime"]),
            cpu_usage_percent=float(info["cpu-load"]),
            memory_usage_percent=100 * (total - free) / total if total else None,
            firmware_version=info.get("version"),
            hardware_version=info.get("board-name"),
            dhcp_leases_count=len(devices) if leases is not None else None,
        )
        return metric, tuple(devices.values())


class OpenWrtUbusAdapter:
    def collect(self, router):
        with RouterHttpClient(router) as client:
            session = client.ubus_call(
                "0" * 32,
                "session",
                "login",
                {
                    "username": router.username,
                    "password": router.password,
                },
            )["ubus_rpc_session"]
            if not isinstance(session, str) or not re.fullmatch(r"[a-f0-9]{32}", session):
                raise RouterProtocolError("Sessão ubus inválida.")
            info = client.ubus_call(session, "system", "info", {})
            board = client.ubus_call(session, "system", "board", {})
            try:
                leases = client.ubus_call(session, "dhcp", "ipv4leases", {}).get("dhcp_leases", [])
            except (RouterCapabilityError, RouterProtocolError):
                leases = None
        devices = {}
        for entry in leases or []:
            device = NetworkDevice(entry["mac"], entry.get("hostname"), entry.get("ip"), "dhcp_lease")
            devices[device.mac_address] = device
        memory = info.get("memory", {})
        total, available = memory.get("total"), memory.get("available", memory.get("free"))
        usage = 100 * (total - available) / total if total and available is not None else None
        metric = NetworkMetric(
            router.id,
            RouterStatus.ONLINE,
            datetime.now(UTC),
            uptime_seconds=int(info["uptime"]),
            memory_usage_percent=usage,
            firmware_version=board.get("release", {}).get("version"),
            hardware_version=board.get("model"),
            dhcp_leases_count=len(devices) if leases is not None else None,
        )
        return metric, tuple(devices.values())

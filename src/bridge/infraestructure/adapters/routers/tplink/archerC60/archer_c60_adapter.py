from datetime import UTC, datetime

from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.tplink.archerC60.protocol import TPLinkLuciSession


class ArcherC60Adapter:
    def collect(self, router):
        with RouterHttpClient(router) as client:
            data = TPLinkLuciSession(client, router).read_status()

        devices = {}
        for key, medium in (("access_devices_wired", "ethernet"), ("access_devices_wireless_host", "wifi")):
            for item in data.get(key, []):
                device = NetworkDevice(
                    mac_address=item.get("macaddr", ""),
                    name=item.get("hostname"),
                    ip_address=item.get("ipaddr") or None,
                    connection_type=medium,
                )
                devices[device.mac_address] = device

        metric = NetworkMetric(
            router.id,
            RouterStatus.ONLINE,
            datetime.now(UTC),
            connected_devices_count=len(devices),
            cpu_usage_percent=self._percentage(data.get("cpu_usage")),
            memory_usage_percent=self._percentage(data.get("mem_usage")),
            wan_ip_address=data.get("wan_ipv4_ipaddr")
            if data.get("wan_ipv4_ipaddr") not in (None, "0.0.0.0")
            else "Sem WAN ativa",
            lan_mac_address=data.get("lan_macaddr"),
            lan_subnet_mask=data.get("lan_ipv4_netmask"),
            wan_mac_address=data.get("wan_macaddr"),
            wifi_networks=tuple(
                str(data[key])
                for key in ("wireless_2g_ssid", "wireless_5g_ssid")
                if data.get(key) and data.get(key.replace("ssid", "enable")) == "on"
            )
            if any(key in data for key in ("wireless_2g_ssid", "wireless_5g_ssid"))
            else None,
            guest_network_enabled=(data.get("guest_2g_enable") == "on" or data.get("guest_5g_enable") == "on")
            if any(key in data for key in ("guest_2g_enable", "guest_5g_enable"))
            else None,
            firmware_version=data.get("firmware_version"),
            hardware_version=data.get("hardware_version"),
        )
        return metric, tuple(devices.values())

    @staticmethod
    def _percentage(value):
        return value * 100 if type(value) in (int, float) else None

    def get_network_metrics(self, router):
        return self.collect(router)[0]

    def list_connected_devices(self, router):
        return self.collect(router)[1]

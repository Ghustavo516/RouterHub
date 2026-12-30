from datetime import UTC, datetime

from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.execeptions.router_error import RouterCapabilityError
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_protocol import WR849NSession


class WR849NAdapter:
    def collect(self, router):
        with RouterHttpClient(router) as client:
            session = WR849NSession(client, router)
            info = session.read("IGD_DEV_INFO")[0]
            hosts = session.read("LAN_HOST_ENTRY")
            wan = session.read("WAN_IP_CONN")
            wifi = session.read("LAN_WLAN")

        devices = {}
        for host in hosts:
            device = NetworkDevice(
                mac_address=host["MACAddress"],
                name=host.get("hostName") or None,
                ip_address=host.get("IPAddress") or None,
                connection_type="dhcp_lease",
            )
            devices[device.mac_address] = device

        metric = NetworkMetric(
            router.id,
            RouterStatus.ONLINE,
            datetime.now(UTC),
            uptime_seconds=int(info["upTime"]),
            wifi_enabled=wifi[0].get("Enable", wifi[0].get("enable")) == "1" if wifi else None,
            firmware_version=info.get("softwareVersion"),
            hardware_version=info.get("hardwareVersion"),
            dhcp_leases_count=len(devices),
            wifi_networks=tuple(entry["SSID"] for entry in wifi if entry.get("status") == "Up"),
            wan_ip_address=next(
                (entry["externalIPAddress"] for entry in wan if entry.get("connectionStatus") == "Connected"), None
            ),
        )
        return metric, tuple(devices.values())

    def get_network_metrics(self, router):
        return self.collect(router)[0]

    def list_connected_devices(self, router):
        raise RouterCapabilityError("O firmware fornece concessões DHCP, sem confirmação de clientes ativos.")

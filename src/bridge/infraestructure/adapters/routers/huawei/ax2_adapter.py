from datetime import UTC, datetime

from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.execeptions.router_error import RouterProtocolError
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.infraestructure.adapters.routers.huawei.protocol import connect


class HuaweiAX2Adapter:
    def collect(self, router):
        data = connect(router)
        hosts = data.get("host_info")

        if not isinstance(hosts, list):
            raise RouterProtocolError("Lista de clientes Huawei indisponível.")

        devices = {}
        filters = data.get("filters")
        blocked = (
            {
                str(entry.get("MACAddress", "")).upper()
                for config in filters
                if isinstance(config, dict)
                for entry in config.get("BMACAddresses", [])
                if isinstance(entry, dict)
            }
            if isinstance(filters, list)
            else None
        )

        reservations = {
            str(entry.get("Chaddr", "")).upper(): entry.get("Yiaddr")
            for entry in (data.get("reservations") or [])
            if isinstance(entry, dict)
        }

        for item in hosts:
            if not isinstance(item, dict):
                continue

            is_blocked = str(item.get("MACAddress", "")).upper() in blocked if blocked is not None else None

            if item.get("Active") is not True and is_blocked is not True:
                continue

            device = NetworkDevice(
                active=item.get("Active") is True,
                mac_address=item.get("MACAddress", ""),
                name=item.get("ActualName") or item.get("HostName"),
                ip_address=item.get("IPAddress") or None,
                connection_type="wifi" if item.get("WlanActive") else "ethernet",
                blocked=str(item.get("MACAddress", "")).upper() in blocked if blocked is not None else None,
                upload_limit_kbps=item.get("DeviceMaxUpLoadRate"),
                download_limit_kbps=item.get("DeviceMaxDownLoadRate"),
                reserved_ip_address=reservations.get(str(item.get("MACAddress", "")).upper()),
            )
            devices[device.mac_address] = device

        info = data.get("device") or {}
        wan = data.get("wan") or {}
        wifi = data.get("wifi")
        guest = data.get("guest")
        networks = None

        if isinstance(wifi, dict) and isinstance(wifi.get("WifiConfig"), list):
            networks = tuple(
                entry["WifiSsid"]
                for entry in wifi["WifiConfig"]
                if entry.get("WifiEnable") is True and entry.get("WifiSsid")
            )

        metric = NetworkMetric(
            router.id,
            RouterStatus.ONLINE,
            datetime.now(UTC),
            uptime_seconds=info.get("UpTime"),
            connected_devices_count=sum(device.active is True for device in devices.values()),
            wan_ip_address=wan.get("IPv4Addr"),
            wan_gateway=wan.get("IPv4Gateway"),
            wan_dns_servers=wan.get("IPv4DnsServers"),
            wan_connection_status=wan.get("ConnectionStatus"),
            wan_connection_type=wan.get("ConnectionType"),
            wan_subnet_mask=wan.get("IPv4Mask"),
            wan_mtu=wan.get("MTU"),
            ipv6_address=wan.get("IPv6Addr"),
            ipv6_gateway=wan.get("IPv6Gateway"),
            ipv6_dns_servers=wan.get("IPv6DnsServers"),
            wifi_networks=networks,
            guest_network_enabled=any(item.get("EnableFrequency") is True for item in guest if isinstance(item, dict))
            if isinstance(guest, list)
            else None,
            firmware_version=info.get("SoftwareVersion"),
            hardware_version=info.get("HardwareVersion"),
        )
        return metric, tuple(devices.values())

    def get_network_metrics(self, router):
        return self.collect(router)[0]

    def list_connected_devices(self, router):
        return self.collect(router)[1]

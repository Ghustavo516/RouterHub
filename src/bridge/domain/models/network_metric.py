from dataclasses import dataclass
from datetime import datetime

from bridge.domain.enums.router_status import RouterStatus


@dataclass(frozen=True, slots=True)
class NetworkMetric:
    router_id: str
    status: RouterStatus
    observed_at: datetime

    uptime_seconds: int | None = None
    connected_devices_count: int | None = None
    cpu_usage_percent: float | None = None
    memory_usage_percent: float | None = None
    wan_ip_address: str | None = None
    wan_gateway: str | None = None
    wan_dns_servers: str | None = None
    wan_connection_status: str | None = None
    wan_connection_type: str | None = None
    wan_subnet_mask: str | None = None
    wan_mac_address: str | None = None
    wan_mtu: int | None = None
    ipv6_address: str | None = None
    ipv6_gateway: str | None = None
    ipv6_dns_servers: str | None = None
    lan_mac_address: str | None = None
    lan_subnet_mask: str | None = None
    firmware_version: str | None = None
    hardware_version: str | None = None
    wifi_networks: tuple[str, ...] | None = None
    dhcp_leases_count: int | None = None
    guest_network_enabled: bool | None = None
    wifi_enabled: bool | None = None

    def __post_init__(self) -> None:
        if not self.router_id.strip():
            raise ValueError("O identificador do roteador é obrigatório.")

        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("A data da coleta deve conter o fuso horário.")

        self._validate_non_negative_integer("O tempo de atividade", self.uptime_seconds)
        self._validate_non_negative_integer("A quantidade de dispositivos", self.connected_devices_count)
        self._validate_non_negative_integer("A quantidade de concessões DHCP", self.dhcp_leases_count)
        self._validate_percentage("O uso de CPU", self.cpu_usage_percent)
        self._validate_percentage("O uso de memória", self.memory_usage_percent)

    @staticmethod
    def _validate_non_negative_integer(name: str, value: int | None) -> None:
        if value is None:
            return

        if type(value) is not int or value < 0:
            raise ValueError(f"{name} deve ser um número inteiro maior ou igual a zero.")

    @staticmethod
    def _validate_percentage(name: str, value: float | None) -> None:
        if value is None:
            return

        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
            raise ValueError(f"{name} deve estar entre 0 e 100.")

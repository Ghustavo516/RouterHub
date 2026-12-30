import re
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address


@dataclass(frozen=True, slots=True)
class NetworkDevice:
    mac_address: str
    name: str | None = None
    ip_address: str | None = None
    connection_type: str | None = None
    active: bool | None = None
    blocked: bool | None = None
    upload_limit_kbps: int | None = None
    download_limit_kbps: int | None = None
    reserved_ip_address: str | None = None

    def __post_init__(self) -> None:
        normalized_mac = self.mac_address.strip().replace("-", ":").upper()

        if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", normalized_mac):
            raise ValueError("O endereço MAC do dispositivo é inválido.")

        object.__setattr__(self, "mac_address", normalized_mac)

        if self.ip_address is not None:
            normalized_ip: IPv4Address | IPv6Address = ip_address(self.ip_address)
            object.__setattr__(
                self,
                "ip_address",
                str(normalized_ip),
            )

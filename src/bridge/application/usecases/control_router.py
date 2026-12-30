from ipaddress import IPv4Address

from bridge.domain.execeptions.router_error import RouterCapabilityError
from bridge.domain.models.network_device import NetworkDevice


class ControlRouter:
    """Validate commands before any router authentication or mutation."""

    def __init__(self, repository, gateway):
        self.repository = repository
        self.gateway = gateway

    def execute(self, router_id: str, action: str, parameters: dict) -> dict:
        router = self.repository.find_by_id(router_id)
        if router is None or not router.controls_enabled:
            raise RouterCapabilityError("Controles desativados ou roteador inexistente.")
        allowed = {
            "set_wifi_enabled": {"enabled"},
            "rename_wifi_network": {"ssid"},
            "block_device": {"mac"},
            "unblock_device": {"mac"},
            "rename_device": {"mac", "name"},
            "limit_bandwidth": {"mac", "upload_kbps", "download_kbps"},
            "reserve_ip_address": {"mac", "ip"},
            "update_ip_reservation": {"mac", "ip"},
            "remove_ip_reservation": {"mac"},
            "set_guest_network": {"enabled"},
        }
        if action not in allowed or not isinstance(parameters, dict) or set(parameters) != allowed[action]:
            raise ValueError("Ação ou parâmetros de controle inválidos.")
        parameters = dict(parameters)
        if "mac" in parameters:
            if not isinstance(parameters["mac"], str):
                raise ValueError("O MAC deve ser texto.")
            parameters["mac"] = NetworkDevice(parameters["mac"]).mac_address
        if "ip" in parameters:
            if not isinstance(parameters["ip"], str):
                raise ValueError("O endereço IPv4 deve ser texto.")
            address = IPv4Address(parameters["ip"])
            if address.is_unspecified or address.is_multicast or address.is_loopback:
                raise ValueError("Endereço IPv4 inválido para reserva.")
            parameters["ip"] = str(address)
        if "name" in parameters:
            name = parameters["name"]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64 or any(ord(c) < 32 for c in name):
                raise ValueError("O nome deve conter de 1 a 64 caracteres imprimíveis.")
        if action == "limit_bandwidth":
            for key in ("upload_kbps", "download_kbps"):
                if type(parameters[key]) is not int or not 0 <= parameters[key] <= 1_000_000:
                    raise ValueError("O limite deve ser inteiro entre 0 e 1000000 Kbps.")
        if action in {"set_guest_network", "set_wifi_enabled"} and type(parameters["enabled"]) is not bool:
            raise ValueError("O estado da rede de convidados deve ser booleano.")
        if action == "rename_wifi_network":
            ssid = parameters["ssid"]
            if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or any(ord(c) < 32 for c in ssid):
                raise ValueError("Nome da rede Wi-Fi inválido.")
        return self.gateway.execute(router, action, parameters)

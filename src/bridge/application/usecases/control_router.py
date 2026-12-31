from ipaddress import IPv4Address

from bridge.domain.execeptions.router_error import RouterCapabilityError
from bridge.domain.models.administration import validate_settings
from bridge.domain.models.network_device import NetworkDevice


class ControlRouter:
    """Validate commands before any router authentication or mutation."""

    def __init__(self, repository, gateway):
        self.repository = repository
        self.gateway = gateway

    def execute(self, router_id: str, action: str, parameters: dict) -> dict:
        router, parameters = self.validate(router_id, action, parameters)
        return self.gateway.execute(router, action, parameters)

    def validate(self, router_id: str, action: str, parameters: dict):
        router = self.repository.find_by_id(router_id)
        if router is None or not router.controls_enabled:
            raise RouterCapabilityError("Controles desativados ou roteador inexistente.")
        if action == "configure_guest_network":
            model = router.model.lower().replace(" ", "").replace("-", "")
            if (
                model != "ax2"
                or not isinstance(parameters, dict)
                or not parameters
                or set(parameters) - {"enabled", "ssid", "password"}
            ):
                raise RouterCapabilityError("Configuração de convidados indisponível neste roteador.")
            if "enabled" in parameters and type(parameters["enabled"]) is not bool:
                raise ValueError("O estado da rede de convidados deve ser booleano.")
            if "ssid" in parameters:
                ssid = parameters["ssid"]
                if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or any(ord(c) < 32 for c in ssid):
                    raise ValueError("Nome da rede de convidados inválido.")
            if "password" in parameters:
                password = parameters["password"]
                if (
                    not isinstance(password, str)
                    or not 8 <= len(password) <= 63
                    or not password.isascii()
                    or any(ord(c) < 32 or ord(c) > 126 for c in password)
                ):
                    raise ValueError("A senha deve ter entre 8 e 63 caracteres ASCII imprimíveis.")
            return router, dict(parameters)
        if action in {"configure_wifi", "configure_dhcp"}:
            model = router.model.lower().replace(" ", "").replace("-", "")
            if model not in {"c60", "archerc60"} and not (model in {"ax2", "tlwr849n"} and action == "configure_wifi"):
                raise RouterCapabilityError("Configuração detalhada não suportada neste modelo.")
            return router, validate_settings(action, parameters)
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
            "reboot": {"confirmation"},
        }
        if action not in allowed or not isinstance(parameters, dict) or set(parameters) != allowed[action]:
            raise ValueError("Ação ou parâmetros de controle inválidos.")
        parameters = dict(parameters)
        if action == "reboot" and parameters["confirmation"] != "REINICIAR":
            raise ValueError("Digite REINICIAR para confirmar a operação.")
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
        model = router.model.lower().replace(" ", "").replace("-", "")
        supported = {
            "ax2": {
                "reboot",
                "rename_wifi_network",
                "block_device",
                "unblock_device",
                "rename_device",
                "limit_bandwidth",
                "reserve_ip_address",
                "update_ip_reservation",
                "remove_ip_reservation",
                "set_guest_network",
                "configure_guest_network",
            },
            "c60": {"set_guest_network", "reboot"},
            "archerc60": {"set_guest_network", "reboot"},
            "tlwr849n": {"set_wifi_enabled", "rename_wifi_network", "reboot"},
        }
        if action not in supported.get(model, set()):
            raise RouterCapabilityError("Ação não implementada neste modelo.")
        return router, parameters

import socket

from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.infraestructure.adapters.routers.registry import resolve_driver


class RouterGateway:
    def is_reachable(self, router, timeout=2.0):
        try:
            with socket.create_connection((router.host, router.port), timeout=timeout):
                return True
        except (OSError, TimeoutError):
            return False

    def collect(self, router):
        driver = resolve_driver(router)
        try:
            return driver.factory().collect(router)
        except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError):
            raise RouterProtocolError("O firmware retornou dados incompatíveis.") from None

    def get_network_metrics(self, router):
        return self.collect(router)[0]

    def list_connected_devices(self, router):
        driver = resolve_driver(router)
        if driver.identifier in {"tplink_wr849n", "mikrotik_rest", "openwrt_ubus"}:
            raise RouterCapabilityError("O protocolo fornece concessões DHCP, sem confirmação de clientes ativos.")
        return self.collect(router)[1]

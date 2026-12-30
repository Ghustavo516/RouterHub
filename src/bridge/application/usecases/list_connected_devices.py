from bridge.application.ports.outbound.router_gateway import RouterGateway
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.router import Router


class ListConnectedDevices:
    def __init__(self, router_gateway: RouterGateway) -> None:
        self._router_gateway = router_gateway

    def execute(self, router: Router) -> tuple[NetworkDevice, ...]:
        return self._router_gateway.list_connected_devices(router)

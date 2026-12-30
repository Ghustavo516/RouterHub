from typing import Protocol

from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.domain.models.router import Router


class RouterGateway(Protocol):
    """Contrato para consultar informações dos roteadores."""

    def get_network_metrics(self, router: Router) -> NetworkMetric:
        """Consulta o estado e as métricas disponíveis do roteador."""
        ...

    def list_connected_devices(self, router: Router) -> tuple[NetworkDevice, ...]:
        """Consulta os dispositivos conectados ao roteador."""
        ...

from typing import Protocol

from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.domain.models.router import Router


class EventPublisher(Protocol):
    def publish(self, router: Router, metric: NetworkMetric, devices: tuple[NetworkDevice, ...]) -> None: ...

    def unavailable(self, router: Router, reachable: bool = False) -> None: ...

from typing import Protocol

from bridge.domain.models.router import Router


class RouterControlGateway(Protocol):
    def execute(self, router: Router, action: str, parameters: dict) -> dict: ...

    def read_settings(self, router: Router) -> dict: ...

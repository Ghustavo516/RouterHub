from typing import Protocol

from bridge.domain.models.router import Router


class DiagnosticGateway(Protocol):
    def execute(self, router: Router, kind: str, name: str | None = None) -> dict: ...

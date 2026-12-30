from typing import Protocol

from bridge.domain.models.router import Router


class RouterRepository(Protocol):
    def list_all(self) -> tuple[Router, ...]: ...

    def find_by_id(self, router_id: str) -> Router | None: ...

from bridge.application.ports.outbound.router_repository import RouterRepository
from bridge.domain.models.router import Router


class ListRouters:
    def __init__(self, router_repository: RouterRepository) -> None:
        self._router_repository = router_repository

    def execute(self) -> tuple[Router, ...]:
        return self._router_repository.list_all()

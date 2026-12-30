from pathlib import Path

from bridge.application.usecases.list_routers import ListRouters
from bridge.infraestructure.adapters.persistence.yaml_router_repository import YamlRouterRepository
from bridge.infraestructure.adapters.routers.router_gateway import RouterGateway


class BridgeConfiguration:
    def __init__(self, routers_file: Path) -> None:
        self.router_repository = YamlRouterRepository(routers_file)
        self.router_gateway = RouterGateway()
        self.list_routers = ListRouters(self.router_repository)

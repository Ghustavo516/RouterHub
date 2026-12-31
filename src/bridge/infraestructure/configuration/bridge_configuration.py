import os
import re
from pathlib import Path

from bridge.application.usecases.list_routers import ListRouters
from bridge.infraestructure.adapters.persistence.yaml_router_repository import (
    EmptyRouterRepository,
    EnvironmentRouterRepository,
    YamlRouterRepository,
)
from bridge.infraestructure.adapters.routers.router_gateway import RouterGateway


class BridgeConfiguration:
    def __init__(self, routers_file: Path, discovered=()) -> None:
        if any(re.fullmatch(r"BRIDGE_ROUTER_\d+_HOST", key) for key in os.environ):
            self.router_repository = EnvironmentRouterRepository(os.environ, discovered)
        elif routers_file.is_file():
            self.router_repository = YamlRouterRepository(routers_file)
        else:
            self.router_repository = EmptyRouterRepository()
        self.router_gateway = RouterGateway()
        self.list_routers = ListRouters(self.router_repository)

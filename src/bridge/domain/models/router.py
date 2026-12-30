from dataclasses import dataclass, field

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.enums.router_capability import RouterCapability


@dataclass(frozen=True, slots=True)
class Router:
    id: str
    name: str
    brand: RouterBrand
    model: str
    host: str

    username: str = field(repr=False)
    password: str = field(repr=False)

    port: int = 80
    use_https: bool = False
    controls_enabled: bool = False
    protocol: str = "auto"

    capabilities: frozenset[RouterCapability] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if type(self.controls_enabled) is not bool:
            raise ValueError("A ativação de controles deve ser booleana.")
        if not self.id.strip():
            raise ValueError("O identificador do roteador é obrigatório.")

        if not self.name.strip():
            raise ValueError("O nome do roteador é obrigatório.")

        if not self.host.strip():
            raise ValueError("O endereço do roteador é obrigatório.")

        if any(character in self.host for character in "/?#@"):
            raise ValueError("Informe somente o IP ou hostname, sem protocolo ou caminho.")

        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("A porta deve estar entre 1 e 65535.")

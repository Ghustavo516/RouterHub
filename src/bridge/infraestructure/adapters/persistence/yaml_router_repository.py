import re
from pathlib import Path

import yaml

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.enums.router_capability import RouterCapability
from bridge.domain.models.router import Router


class YamlRouterRepository:
    def __init__(self, file_path: Path) -> None:
        self._file_path = file_path
        self._routers = self._load()

    def list_all(self) -> tuple[Router, ...]:
        return self._routers

    def find_by_id(self, router_id: str) -> Router | None:
        return next((router for router in self._routers if router.id == router_id), None)

    def _load(self) -> tuple[Router, ...]:
        try:
            content = self._file_path.read_text(encoding="utf-8")
        except OSError:
            raise ValueError("Não foi possível ler o arquivo de roteadores.") from None

        try:
            configuration = yaml.safe_load(content)
        except yaml.YAMLError:
            raise ValueError("O arquivo de roteadores contém YAML inválido.") from None

        if not isinstance(configuration, dict):
            raise ValueError("A configuração deve ser um objeto YAML.")

        if type(configuration.get("read_only")) is not bool:
            raise ValueError("A configuração deve declarar read_only como booleano; use true para somente leitura.")

        entries = configuration.get("routers")

        if not isinstance(entries, list) or not entries:
            raise ValueError("Cadastre ao menos um roteador.")

        self._read_only = configuration.get("read_only", True)

        routers = tuple(
            self._parse_router(entry, index)
            for index, entry in enumerate(entries, 1)
            if not isinstance(entry, dict) or entry.get("enabled", True) is not False
        )
        identifiers = [router.id for router in routers]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Existem identificadores de roteador duplicados.")

        return routers

    def _parse_router(self, entry: object, index: int) -> Router:
        if not isinstance(entry, dict):
            raise ValueError(f"O cadastro do roteador {index} deve ser um objeto.")

        required_fields = ("id", "name", "brand", "model", "host", "password")

        for field_name in required_fields:
            value = entry.get(field_name)

            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"O campo {field_name} do roteador {index} é obrigatório.")

        if not isinstance(entry.get("username", "admin"), str):
            raise ValueError(f"O usuário do roteador {index} deve ser texto.")

        port = entry.get("port", 443 if entry.get("use_https") is True else 80)
        use_https = entry.get("use_https", False)

        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError(f"A porta do roteador {index} é inválida.")

        if type(use_https) is not bool:
            raise ValueError(f"O campo use_https do roteador {index} deve ser booleano.")

        try:
            brand = RouterBrand(entry["brand"])
        except ValueError:
            brand = RouterBrand.GENERIC

        model = entry["model"].lower().replace(" ", "").replace("-", "")
        capabilities = set()
        supported = (brand == RouterBrand.HUAWEI and model == "ax2") or (
            brand == RouterBrand.TP_LINK and model in {"c60", "archerc60", "tlwr849n"}
        )
        if supported:
            capabilities.update({RouterCapability.READ_NETWORK_METRICS, RouterCapability.READ_WIFI_NETWORKS})
            if model != "tlwr849n":
                capabilities.add(RouterCapability.READ_CONNECTED_DEVICES)

        return Router(
            id=entry["id"].strip(),
            name=entry["name"].strip(),
            brand=brand,
            model=entry["model"].strip(),
            host=entry["host"].strip(),
            username=entry.get("username") or "admin",
            password=entry["password"],
            port=port,
            use_https=use_https,
            protocol=entry.get("protocol", "auto"),
            controls_enabled=not self._read_only and entry.get("controls_enabled") is True,
            capabilities=frozenset(capabilities),
        )


class EnvironmentRouterRepository(YamlRouterRepository):
    """Unlimited BRIDGE_ROUTER_N_* entries, with the same validation as the YAML catalog."""

    def __init__(self, environment, discovered=()):
        self._read_only = environment.get("BRIDGE_READ_ONLY", "true").lower() != "false"
        matches = {}
        for key, value in environment.items():
            match = re.fullmatch(
                r"BRIDGE_ROUTER_(\d+)_"
                r"(HOST|USER|USERNAME|PASSWORD|NAME|BRAND|MODEL|PROTOCOL|PORT|HTTPS|CONTROLS_ENABLED)",
                key,
            )
            if match:
                matches.setdefault(int(match[1]), {})[match[2]] = value
        identified = {item["host"]: item for item in discovered}
        routers = []
        for index, fields in sorted(matches.items()):
            host = fields.get("HOST", "").strip()
            detected = identified.get(host, {})
            model = fields.get("MODEL") or detected.get("model") or "Desconhecido"
            brand = fields.get("BRAND") or detected.get("brand") or "generic"
            entry = {
                "id": f"router_{index}",
                "name": fields.get("NAME") or f"Roteador {index}",
                "brand": brand,
                "model": model,
                "host": host,
                "username": fields.get("USERNAME") or fields.get("USER") or "admin",
                "password": fields.get("PASSWORD"),
                "protocol": fields.get("PROTOCOL", "auto"),
                "use_https": fields.get("HTTPS", "false").lower() == "true",
                "controls_enabled": fields.get("CONTROLS_ENABLED", "false").lower() == "true",
            }
            if "PORT" in fields:
                try:
                    entry["port"] = int(fields["PORT"])
                except ValueError:
                    raise ValueError(f"A porta do roteador {index} é inválida.") from None
            routers.append(self._parse_router(entry, index))
        self._routers = tuple(routers)


class EmptyRouterRepository:
    def list_all(self):
        return ()

    def find_by_id(self, router_id):
        return None

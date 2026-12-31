from bridge.application.ports.outbound.diagnostic_gateway import DiagnosticGateway
from bridge.domain.models.router import Router


class NetworkDiagnostics:
    def __init__(self, gateway: DiagnosticGateway):
        self.gateway = gateway

    def execute(self, router: Router, kind: str, name: str | None = None) -> dict:
        if not isinstance(kind, str) or kind not in {"tcp", "ping", "traceroute", "dns"}:
            raise ValueError("Diagnóstico inválido.")
        if name is not None and kind != "dns":
            raise ValueError("Destino personalizado permitido somente para resolução DNS.")
        return self.gateway.execute(router, kind, name)

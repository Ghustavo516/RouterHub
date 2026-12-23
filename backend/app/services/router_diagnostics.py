from datetime import datetime, timezone
import socket
import time


def probe_host(host: str) -> dict:
    """Check whether the router's common management ports accept a TCP connection."""
    results: list[int] = []
    elapsed_ms: float | None = None
    for port in (80, 443):
        started = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=1.2):
                results.append(port)
                elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        except (OSError, TimeoutError):
            continue
    return {
        "reachable": bool(results),
        "openPorts": results,
        "latencyMs": elapsed_ms,
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "message": (
            "Interface de administração acessível. A autenticação e as funções ainda não foram verificadas."
            if results else "Não foi possível alcançar a interface nas portas 80 ou 443."
        ),
    }

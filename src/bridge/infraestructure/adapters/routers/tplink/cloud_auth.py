"""TP-Link ID authentication only: no account binding or remote configuration."""

import hashlib
import re
import time
from urllib.parse import urlparse

import httpx

from bridge.domain.execeptions.router_error import (
    RouterAuthenticationError,
    RouterConnectionError,
    RouterProtocolError,
)

_tokens: dict[str, tuple[float, str]] = {}


def get_token(username: str, password: str, origin: str) -> str:
    parsed = urlparse(origin)
    if parsed.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+-eweb\.tplinkcloud\.com", parsed.hostname or ""):
        raise RouterProtocolError("O portal de autenticação anunciado não é um domínio TP-Link autorizado.")
    if parsed.port not in {None, 443} or parsed.username or parsed.password or parsed.path not in {"", "/"}:
        raise RouterProtocolError("Endereço de autenticação TP-Link inválido.")

    key = hashlib.sha256((origin + "\0" + username + "\0" + password).encode()).hexdigest()
    cached = _tokens.get(key)
    if cached and time.monotonic() - cached[0] < 900:
        return cached[1]
    try:
        with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                origin.rstrip("/") + "/v2/accounts/login",
                json={"cloudUserName": username, "cloudPassword": password},
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError:
        raise RouterConnectionError("Não foi possível autenticar no serviço TP-Link ID.") from None
    except ValueError:
        raise RouterProtocolError("Resposta inválida do serviço TP-Link ID.") from None

    if not isinstance(data, dict) or data.get("error_code") != 0:
        raise RouterAuthenticationError("O serviço TP-Link ID recusou o login.")

    token = data.get("result", {}).get("token")
    if not isinstance(token, str) or not token:
        raise RouterProtocolError("O serviço TP-Link ID não forneceu uma sessão válida.")
    _tokens[key] = time.monotonic(), token
    return token

"""Connector for the SCRAM login used by Huawei AX2 firmware.

The handshake mirrors the JavaScript served by the device itself. No router
password or session cookie is ever returned to the browser or written to logs.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from bridge.domain.execeptions.router_error import RouterAuthenticationError as RouterLoginError
from bridge.domain.execeptions.router_error import RouterProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient


def _signature(message: str | bytes, key: str | bytes) -> bytes:
    """Match CryptoJS.HmacSHA256(message, key) argument order."""
    key_bytes = key.encode() if isinstance(key, str) else key
    message_bytes = message.encode() if isinstance(message, str) else message
    return hmac.new(key_bytes, message_bytes, hashlib.sha256).digest()


def connect(router: Router) -> dict:
    with RouterHttpClient(router) as client:
        return _connect(client, router.username, router.password)


def _connect(client: RouterHttpClient, username: str, password: str, action=None) -> dict:
    def request(path: str, payload: dict | None = None) -> dict | list:
        if payload is not None:
            if path in {"/api/system/user_login_nonce", "/api/system/user_login_proof"}:
                return client.post_json(path, payload)
            return client.write_json(path, payload)
        return client.get_json(path)

    html = client.get_text("/html/index.html")
    csrf_param = re.search(r'<meta name="csrf_param" content="([^"]+)"', html)
    csrf_token = re.search(r'<meta name="csrf_token" content="([^"]+)"', html)
    if not csrf_param or not csrf_token or "g_userScram = 1" not in html:
        raise RouterProtocolError("Este firmware Huawei não expõe o login SCRAM esperado.")
    csrf = {"csrf_param": csrf_param.group(1), "csrf_token": csrf_token.group(1)}

    first_nonce = secrets.token_hex(32)
    challenge = request(
        "/api/system/user_login_nonce",
        {
            "data": {"username": username, "firstnonce": first_nonce},
            "csrf": csrf,
        },
    )

    if not isinstance(challenge, dict):
        raise RouterProtocolError("Resposta inválida ao iniciar a autenticação.")
    if challenge.get("err") != 0:
        raise RouterLoginError("O roteador recusou o usuário ou bloqueou novas tentativas de login.")
    try:
        salt = bytes.fromhex(challenge["salt"])
        iterations = int(challenge["iterations"])
        final_nonce = challenge["servernonce"]
        if (
            not 1 <= iterations <= 1_000_000
            or not isinstance(final_nonce, str)
            or not final_nonce.startswith(first_nonce)
        ):
            raise ValueError("Invalid challenge")
        salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
        client_key = _signature(salted, "Client Key")
        server_key = _signature(salted, "Server Key")
        auth_message = f"{first_nonce},{final_nonce},{final_nonce}"
        client_signature = _signature(hashlib.sha256(client_key).digest(), auth_message)
        client_proof = bytes(a ^ b for a, b in zip(client_key, client_signature, strict=True)).hex()
    except (KeyError, TypeError, ValueError) as exc:
        raise RouterProtocolError("Desafio de autenticação inválido recebido do roteador.") from exc

    csrf = {
        "csrf_param": challenge.get("csrf_param", csrf["csrf_param"]),
        "csrf_token": challenge.get("csrf_token", csrf["csrf_token"]),
    }
    result = request(
        "/api/system/user_login_proof",
        {
            "data": {"clientproof": client_proof, "finalnonce": final_nonce},
            "csrf": csrf,
        },
    )

    if not isinstance(result, dict):
        raise RouterProtocolError("Resposta inválida ao concluir a autenticação.")
    if result.get("err") != 0:
        code = result.get("err")
        detail = f" (código {code})" if type(code) is int else ""
        raise RouterLoginError("O roteador Huawei recusou o login" + detail + ".")
    expected_server_proof = _signature(server_key, auth_message).hex()
    rsa_key = result.get("rsan")

    try:
        expected_key_proof = _signature(bytes.fromhex(rsa_key), server_key).hex() if isinstance(rsa_key, str) else ""
    except ValueError as exc:
        raise RouterProtocolError("Chave de segurança inválida recebida do roteador.") from exc

    if not hmac.compare_digest(
        str(result.get("serversignature", "")), expected_server_proof
    ) or not hmac.compare_digest(str(result.get("rsapubkeysignature", "")), expected_key_proof):
        raise RouterProtocolError("A assinatura de segurança do roteador não confere.")

    if action is not None:
        return action(
            request,
            {
                "csrf_param": result.get("csrf_param", csrf["csrf_param"]),
                "csrf_token": result.get("csrf_token", csrf["csrf_token"]),
            },
        )

    def safe_get(path: str) -> dict | list | None:
        try:
            value = request(path)
            return (
                value
                if isinstance(value, (dict, list)) and not (isinstance(value, dict) and "ERRORSTATUS" in value)
                else None
            )
        except RouterProtocolError:
            return None

    device = safe_get("/api/system/deviceinfo")
    heartbeat = safe_get("/api/system/heartbeat")
    wan = safe_get("/api/ntwk/wan?type=active")
    device_count = safe_get("/api/system/device_count")
    host_info = safe_get("/api/system/HostInfo")
    wifi = safe_get("/api/ntwk/WlanGuideBasic?type=notshowpassall")
    guest = safe_get("/api/ntwk/guest_network?type=notshowpassall")
    reservations = safe_get("/api/ntwk/lan_ipaddressreserve")
    filters = safe_get("/api/ntwk/wlanfilterenhance")
    return {
        "authenticated": True,
        "device": device,
        "heartbeat": heartbeat,
        "wan": wan,
        "device_count": device_count,
        "host_info": host_info,
        "wifi": wifi,
        "guest": guest,
        "reservations": reservations,
        "filters": filters,
    }

"""Connector for the SCRAM login used by Huawei AX2 firmware.

The handshake mirrors the JavaScript served by the device itself. No router
password or session cookie is ever returned to the browser or written to logs.
"""

from __future__ import annotations

import hashlib
import hmac
import http.cookiejar
import json
import re
import secrets
import urllib.error
import urllib.request
from typing import Callable


class RouterLoginError(Exception):
    pass


class RouterProtocolError(Exception):
    pass


def _signature(message: str | bytes, key: str | bytes) -> bytes:
    """Match CryptoJS.HmacSHA256(message, key) argument order."""
    key_bytes = key.encode() if isinstance(key, str) else key
    message_bytes = message.encode() if isinstance(message, str) else message
    return hmac.new(key_bytes, message_bytes, hashlib.sha256).digest()


def connect(host: str, username: str, password: str, action: Callable | None = None) -> dict:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = f"http://{host}"

    def request(path: str, payload: dict | None = None) -> dict | str:
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"_ResponseFormat": "JSON", "X-Requested-With": "XMLHttpRequest"}
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(base + path, data=body, headers=headers)
        try:
            with opener.open(req, timeout=5) as response:
                raw = response.read(1_000_000)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RouterProtocolError("O roteador não respondeu à API de autenticação.") from exc
        try:
            return json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise RouterProtocolError("O firmware respondeu em um formato de autenticação desconhecido.") from exc

    try:
        with opener.open(base + "/html/index.html", timeout=5) as response:
            html = response.read(100_000).decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RouterProtocolError("Não foi possível abrir o painel do roteador.") from exc
    csrf_param = re.search(r'<meta name="csrf_param" content="([^"]+)"', html)
    csrf_token = re.search(r'<meta name="csrf_token" content="([^"]+)"', html)
    if not csrf_param or not csrf_token or "g_userScram = 1" not in html:
        raise RouterProtocolError("Este firmware Huawei não expõe o login SCRAM esperado.")
    csrf = {"csrf_param": csrf_param.group(1), "csrf_token": csrf_token.group(1)}

    first_nonce = secrets.token_hex(32)
    challenge = request("/api/system/user_login_nonce", {
        "data": {"username": username, "firstnonce": first_nonce}, "csrf": csrf,
    })
    if not isinstance(challenge, dict):
        raise RouterProtocolError("Resposta inválida ao iniciar a autenticação.")
    if challenge.get("err") != 0:
        raise RouterLoginError("O roteador recusou o usuário ou bloqueou novas tentativas de login.")
    try:
        salt = bytes.fromhex(challenge["salt"])
        iterations = int(challenge["iterations"])
        final_nonce = challenge["servernonce"]
        if not 1 <= iterations <= 1_000_000 or not isinstance(final_nonce, str) or not final_nonce.startswith(first_nonce):
            raise ValueError("Invalid challenge")
        salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
        client_key = _signature(salted, "Client Key")
        server_key = _signature(salted, "Server Key")
        auth_message = f"{first_nonce},{final_nonce},{final_nonce}"
        client_signature = _signature(hashlib.sha256(client_key).digest(), auth_message)
        client_proof = bytes(a ^ b for a, b in zip(client_key, client_signature)).hex()
    except (KeyError, TypeError, ValueError) as exc:
        raise RouterProtocolError("Desafio de autenticação inválido recebido do roteador.") from exc

    csrf = {"csrf_param": challenge.get("csrf_param", ""), "csrf_token": challenge.get("csrf_token", "")}
    result = request("/api/system/user_login_proof", {
        "data": {"clientproof": client_proof, "finalnonce": final_nonce}, "csrf": csrf,
    })
    if not isinstance(result, dict):
        raise RouterProtocolError("Resposta inválida ao concluir a autenticação.")
    if result.get("err") != 0:
        raise RouterLoginError(
            "O roteador recusou o login. Confira a senha no painel original; "
            "se ela funcionar lá, este firmware exige ajuste no conector."
        )
    expected_server_proof = _signature(server_key, auth_message).hex()
    rsa_key = result.get("rsan")
    try:
        expected_key_proof = _signature(bytes.fromhex(rsa_key), server_key).hex() if isinstance(rsa_key, str) else ""
    except ValueError as exc:
        raise RouterProtocolError("Chave de segurança inválida recebida do roteador.") from exc
    if not hmac.compare_digest(str(result.get("serversignature", "")), expected_server_proof) or not hmac.compare_digest(str(result.get("rsapubkeysignature", "")), expected_key_proof):
        raise RouterProtocolError("A assinatura de segurança do roteador não confere.")

    if action is not None:
        csrf = {"csrf_param": result.get("csrf_param", ""), "csrf_token": result.get("csrf_token", "")}
        return action(request, csrf)

    def safe_get(path: str) -> dict | list | None:
        try:
            value = request(path)
            return value if isinstance(value, (dict, list)) and not (isinstance(value, dict) and "ERRORSTATUS" in value) else None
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
        "authenticated": True, "device": device, "heartbeat": heartbeat, "wan": wan,
        "device_count": device_count, "host_info": host_info, "wifi": wifi, "guest": guest,
        "reservations": reservations, "filters": filters,
    }


def _post(request: Callable, path: str, data: dict, csrf: dict) -> None:
    response = request(path, {"data": data, "csrf": csrf})
    if not isinstance(response, dict) or response.get("errcode") != 0:
        code = response.get("errcode") if isinstance(response, dict) else "resposta inválida"
        raise RouterProtocolError(f"O roteador recusou a alteração (código {code}).")


def set_blocked(host: str, username: str, password: str, mac: str, blocked: bool) -> dict:
    mac = mac.upper()

    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        filters = request("/api/ntwk/wlanfilterenhance")
        if not isinstance(hosts, list) or not isinstance(filters, list) or len(filters) < 2:
            raise RouterProtocolError("Este firmware não disponibiliza o filtro MAC esperado.")
        target = next((item for item in hosts if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac), None)
        if target is None:
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")
        payload = {}
        for index, config in enumerate(filters[:2]):
            if not isinstance(config, dict) or config.get("MACAddressControlEnabled") is not True or config.get("MacFilterPolicy") != 0:
                raise RouterProtocolError("O filtro MAC deste roteador não está no modo de bloqueio compatível.")
            black = config.get("BMACAddresses")
            white = config.get("WMACAddresses")
            if not isinstance(black, list) or not isinstance(white, list):
                raise RouterProtocolError("O roteador retornou uma lista MAC inválida.")
            new_black = [item for item in black if str(item.get("MACAddress", "")).upper() != mac]
            new_white = [item for item in white if str(item.get("MACAddress", "")).upper() != mac]
            if blocked:
                new_black.append({"HostName": str(target.get("ActualName") or target.get("HostName") or "Dispositivo"), "MACAddress": mac})
            else:
                new_white.append({"HostName": str(target.get("ActualName") or target.get("HostName") or "Dispositivo"), "MACAddress": mac})
            updated = {key: value for key, value in config.items() if key not in ("BMACAddresses", "WMACAddresses")}
            updated["BMacFilters"] = new_black
            updated["WMacFilters"] = new_white
            payload["config2g" if index == 0 else "config5g"] = updated
        _post(request, "/api/ntwk/wlanfilterenhance", payload, csrf)
        confirmed = request("/api/ntwk/wlanfilterenhance")
        if not isinstance(confirmed, list) or len(confirmed) < 2 or any(
            any(str(item.get("MACAddress", "")).upper() == mac for item in config.get("BMACAddresses", [])) != blocked
            for config in confirmed[:2] if isinstance(config, dict)
        ):
            raise RouterProtocolError("A alteração não foi confirmada pelo roteador.")
        return {"blocked": blocked}

    return connect(host, username, password, operation)


def set_bandwidth(host: str, username: str, password: str, mac: str, upload: int, download: int) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        if not isinstance(hosts, list):
            raise RouterProtocolError("A lista de dispositivos não está disponível.")
        target = next((item for item in hosts if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac.upper()), None)
        if target is None:
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")
        updated = dict(target)
        updated["DeviceMaxUpLoadRate"] = upload
        updated["DeviceMaxDownLoadRate"] = download
        updated["DeviceDownRateEnable"] = bool(upload or download)
        _post(request, "/api/app/qosclass_host", updated, csrf)
        confirmed = request("/api/system/HostInfo")
        match = next((item for item in confirmed if isinstance(item, dict) and item.get("ID") == target.get("ID")), None) if isinstance(confirmed, list) else None
        if not match or int(match.get("DeviceMaxUpLoadRate") or 0) != upload or int(match.get("DeviceMaxDownLoadRate") or 0) != download or bool(match.get("DeviceDownRateEnable")) != bool(upload or download):
            raise RouterProtocolError("O limite de velocidade não foi confirmado pelo roteador.")
        return {"uploadKbps": upload, "downloadKbps": download, "enabled": bool(upload or download)}

    return connect(host, username, password, operation)


def rename_device(host: str, username: str, password: str, mac: str, name: str) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        hosts = request("/api/system/HostInfo")
        if not isinstance(hosts, list):
            raise RouterProtocolError("A lista de dispositivos não está disponível.")
        target = next((item for item in hosts if isinstance(item, dict) and str(item.get("MACAddress", "")).upper() == mac.upper()), None)
        if not target or not target.get("ID"):
            raise RouterProtocolError("O dispositivo ainda não foi identificado pelo roteador.")
        _post(request, "/api/system/changedevicename", {"action": "update", "data": [{"ActualName": name, "ID": target["ID"]}]}, csrf)
        confirmed = request("/api/system/HostInfo")
        if not isinstance(confirmed, list) or not any(isinstance(item, dict) and item.get("ID") == target["ID"] and item.get("ActualName") == name for item in confirmed):
            raise RouterProtocolError("O novo nome não foi confirmado pelo roteador.")
        return {"name": name}

    return connect(host, username, password, operation)


def change_reservation(host: str, username: str, password: str, mac: str, ip: str | None, action: str) -> dict:
    def operation(request: Callable, csrf: dict) -> dict:
        existing = request("/api/ntwk/lan_ipaddressreserve")
        if not isinstance(existing, list):
            raise RouterProtocolError("O servidor DHCP não retornou as reservas.")
        current = next((item for item in existing if isinstance(item, dict) and str(item.get("Chaddr", "")).upper() == mac.upper()), None)
        if action == "create" and current:
            raise RouterProtocolError("Este MAC já tem uma reserva neste roteador.")
        if action != "create" and not current:
            raise RouterProtocolError("Reserva não encontrada neste roteador.")
        if action != "delete" and any(isinstance(item, dict) and item.get("Yiaddr") == ip and item is not current for item in existing):
            raise RouterProtocolError("Este IP já está reservado no roteador.")
        data = dict(current) if current else {"ID": "", "Enable": True, "Chaddr": mac.upper(), "Yiaddr": ""}
        if ip is not None:
            data["Yiaddr"] = ip
        _post(request, "/api/ntwk/lan_ipaddressreserve", {"data": data, "action": action}, csrf)
        confirmed = request("/api/ntwk/lan_ipaddressreserve")
        found = next((item for item in confirmed if isinstance(item, dict) and str(item.get("Chaddr", "")).upper() == mac.upper()), None) if isinstance(confirmed, list) else None
        if (action == "delete" and found) or (action != "delete" and (not found or found.get("Yiaddr") != ip)):
            raise RouterProtocolError("A reserva não foi confirmada pelo roteador.")
        return {"mac": mac.upper(), "ip": ip, "action": action}

    return connect(host, username, password, operation)

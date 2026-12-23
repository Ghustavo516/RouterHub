"""Client for the local encrypted LuCI API used by some TP-Link firmwares.

This matches the AES/RSA exchange served by the device's own login page. It
does not assume every TP-Link model has this protocol.
"""

from __future__ import annotations

import base64
import hashlib
import http.cookiejar
import json
import secrets
import string
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import padding as symmetric_padding
from cryptography.hazmat.primitives.asymmetric import padding as rsa_padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class TPLinkProtocolError(Exception):
    pass


class TPLinkLoginError(Exception):
    pass


def _rsa_encrypt(value: str, modulus: str, exponent: str) -> str:
    key = rsa.RSAPublicNumbers(int(exponent, 16), int(modulus, 16)).public_key()
    return key.encrypt(value.encode(), rsa_padding.PKCS1v15()).hex().rjust(len(modulus), "0")


class TPLinkLuciSession:
    def __init__(self, host: str, username: str, password: str):
        self.base = f"http://{host}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.stok = ""
        auth = self._plain("/login?form=auth", {"operation": "read"})
        keys = self._plain("/login?form=keys", {"operation": "read"})
        try:
            auth_data = auth["data"]
            password_key = keys["data"]["password"]
            modulus, exponent = auth_data["key"]
            self.seq = int(auth_data["seq"])
            self.modulus = modulus
            self.exponent = exponent
            self.key = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
            self.iv = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
            self.hash = hashlib.md5((username + password).encode()).hexdigest()
            encrypted_password = _rsa_encrypt(password, password_key[0], password_key[1])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise TPLinkProtocolError("Este firmware TP-Link não expõe as chaves de login esperadas.") from exc
        result = self._encrypted("/login?form=login", {"operation": "login", "password": encrypted_password}, login=True)
        if not result.get("success"):
            raise TPLinkLoginError("A TP-Link recusou o login ou já há outra sessão administrativa ativa.")
        token = result.get("data", {}).get("stok")
        if not isinstance(token, str) or not token or not all(char.isalnum() or char in "_-" for char in token):
            raise TPLinkProtocolError("A TP-Link não retornou um token de sessão válido.")
        self.stok = token
        self.mode = keys.get("data", {}).get("mode")

    def _request(self, path: str, data: dict) -> dict:
        body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(
            self.base + "/cgi-bin/luci/;stok=" + self.stok + path,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"},
        )
        try:
            with self.opener.open(req, timeout=6) as response:
                raw = response.read(1_000_000)
            value = json.loads(raw)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise TPLinkProtocolError("A API local da TP-Link não respondeu no formato esperado.") from exc
        if not isinstance(value, dict):
            raise TPLinkProtocolError("Resposta inválida da API local TP-Link.")
        return value

    def _plain(self, path: str, data: dict) -> dict:
        result = self._request(path, data)
        if result.get("success") is not True:
            raise TPLinkProtocolError("A TP-Link recusou a leitura das chaves de login.")
        return result

    def _encrypted(self, path: str, data: dict, login: bool = False) -> dict:
        plaintext = urllib.parse.urlencode(data)
        padder = symmetric_padding.PKCS7(128).padder()
        padded = padder.update(plaintext.encode()) + padder.finalize()
        encryptor = Cipher(algorithms.AES(self.key.encode()), modes.CBC(self.iv.encode())).encryptor()
        cipher_text = base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()
        key_part = f"k={self.key}&i={self.iv}&" if login else ""
        signature_text = f"{key_part}h={self.hash}&s={self.seq + len(cipher_text)}"
        signature = "".join(_rsa_encrypt(signature_text[index:index + 53], self.modulus, self.exponent)
                            for index in range(0, len(signature_text), 53))
        response = self._request(path, {"sign": signature, "data": cipher_text})
        encoded = response.get("data")
        if not isinstance(encoded, str):
            raise TPLinkProtocolError("A TP-Link não retornou uma resposta cifrada.")
        try:
            decryptor = Cipher(algorithms.AES(self.key.encode()), modes.CBC(self.iv.encode())).decryptor()
            padded_response = decryptor.update(base64.b64decode(encoded)) + decryptor.finalize()
            unpadder = symmetric_padding.PKCS7(128).unpadder()
            result = json.loads((unpadder.update(padded_response) + unpadder.finalize()).decode())
        except (ValueError, TypeError) as exc:
            raise TPLinkProtocolError("Não foi possível verificar a resposta cifrada da TP-Link.") from exc
        if not isinstance(result, dict):
            raise TPLinkProtocolError("Resposta decifrada inválida da TP-Link.")
        return result

    def read(self, path: str, **params) -> dict:
        return self._encrypted(path, {"operation": "read", **params})

    def write(self, path: str, **params) -> dict:
        return self._encrypted(path, {"operation": "write", **params})


def read_telemetry(host: str, username: str, password: str) -> dict:
    session = TPLinkLuciSession(host, username, password)
    result = session.read("/admin/status?form=all")
    if result.get("success") is not True or not isinstance(result.get("data"), dict):
        raise TPLinkProtocolError("O Archer não retornou o estado do equipamento.")
    data = result["data"]
    devices = {}
    for key, medium in (("access_devices_wired", "Rede local"), ("access_devices_wireless_host", "Wi-Fi")):
        for item in data.get(key, []):
            if not isinstance(item, dict):
                continue
            mac = str(item.get("macaddr") or "").upper()
            if not mac:
                continue
            devices[mac] = {
                "name": str(item.get("hostname") or "Dispositivo"),
                "ip": str(item.get("ipaddr") or ""),
                "mac": mac,
                "medium": medium,
            }
    ssids = [str(data[key]) for key in ("wireless_2g_ssid", "wireless_5g_ssid")
             if data.get(key) and data.get(key.replace("ssid", "enable")) == "on"]
    cpu = data.get("cpu_usage")
    memory = data.get("mem_usage")
    wan = data.get("wan_ipv4_ipaddr")
    return {
        "clients": len(devices),
        "cpu": round(cpu * 100) if isinstance(cpu, (float, int)) else None,
        "memory": round(memory * 100) if isinstance(memory, (float, int)) else None,
        "uptime": "—",
        "wanIp": str(wan) if wan and wan != "0.0.0.0" else "—",
        "wifiNetworks": ssids,
        "guestEnabled": data.get("guest_2g_enable") == "on" or data.get("guest_5g_enable") == "on",
        "devices": list(devices.values()),
        "blockedMacs": [],
        "reservations": [],
        "capabilities": ["Leitura de clientes", "Leitura de Wi-Fi", "Leitura CPU e RAM", "Convidados"],
        "mode": session.mode,
    }


def set_guest(host: str, username: str, password: str, enabled: bool) -> dict:
    session = TPLinkLuciSession(host, username, password)
    path = "/admin/wireless?form=guest&form=guest_2g&form=guest_5g"
    current = session.read(path)
    if current.get("success") is not True or not isinstance(current.get("data"), dict):
        raise TPLinkProtocolError("A configuração de convidados não está disponível.")
    data = current["data"]
    fields = {key: data[key] for key in ("guest_access", "guest_isolate", "guest_2g_enable", "guest_2g_ssid",
                                             "guest_2g_hidden", "guest_5g_enable", "guest_5g_ssid", "guest_5g_hidden") if key in data}
    if not all(key in fields for key in ("guest_2g_enable", "guest_5g_enable", "guest_2g_ssid", "guest_5g_ssid")):
        raise TPLinkProtocolError("Este firmware não oferece os campos de convidados esperados.")
    fields["guest_2g_enable"] = "on" if enabled else "off"
    fields["guest_5g_enable"] = "on" if enabled else "off"
    result = session.write(path, **fields)
    if result.get("success") is not True:
        raise TPLinkProtocolError("A TP-Link recusou a alteração da rede de convidados.")
    confirmed = session.read(path)
    config = confirmed.get("data", {})
    if confirmed.get("success") is not True or any(config.get(key) != fields[key] for key in ("guest_2g_enable", "guest_5g_enable")):
        raise TPLinkProtocolError("A alteração não foi confirmada pela TP-Link.")
    return {"enabled": enabled}

"""Client for the local encrypted LuCI API used by some TP-Link firmwares.

This matches the AES/RSA exchange served by the device's own login page. It
does not assume every TP-Link model has this protocol.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import string
import urllib.parse

from cryptography.hazmat.primitives import padding as symmetric_padding
from cryptography.hazmat.primitives.asymmetric import padding as rsa_padding
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from bridge.domain.execeptions.router_error import RouterAuthenticationError as TPLinkLoginError
from bridge.domain.execeptions.router_error import RouterProtocolError as TPLinkProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.tplink.archerC60.settings import SECTIONS, WRITE_FIELDS
from bridge.infraestructure.adapters.routers.tplink.cloud_auth import get_token


def _rsa_encrypt(value: str, modulus: str, exponent: str) -> str:
    key = rsa.RSAPublicNumbers(int(exponent, 16), int(modulus, 16)).public_key()
    return key.encrypt(value.encode(), rsa_padding.PKCS1v15()).hex().rjust(len(modulus), "0")


class TPLinkLuciSession:
    def __init__(self, client: RouterHttpClient, router: Router):
        self.client = client
        self._controls_enabled = router.controls_enabled
        username, password = "admin", router.password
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

        if "@" in router.username:
            portal = self._plain("/login?form=get_eweb_url", {"operation": "read"})
            origin = portal.get("data", {}).get("origin_url")
            if not isinstance(origin, str):
                raise TPLinkProtocolError("O firmware não anunciou um portal de autenticação TP-Link ID.")
            token = get_token(router.username, router.password, origin)
            self.hash = token
            result = self._encrypted("/login?form=cloud_login", {"operation": "login", "token": token}, login=True)
        else:
            result = self._encrypted(
                "/login?form=login", {"operation": "login", "password": encrypted_password}, login=True
            )

        if not result.get("success"):
            reasons = {
                "exceeded max attempts": "O Archer C60 bloqueou temporariamente novas tentativas de login.",
                "user conflict": "Já existe uma sessão administrativa ativa no Archer C60.",
                "login failed": "O Archer C60 recusou as credenciais de administração.",
                "password incorrect": "O Archer C60 recusou a senha de administração.",
            }
            raise TPLinkLoginError(reasons.get(result.get("errorcode"), "O Archer C60 recusou a autenticação."))
        token = result.get("data", {}).get("stok")
        if not isinstance(token, str) or not token or not all(char.isalnum() or char in "_-" for char in token):
            raise TPLinkProtocolError("A TP-Link não retornou um token de sessão válido.")
        self.stok = token
        self.mode = keys.get("data", {}).get("mode")

    def _request(self, path: str, data: dict, operation: str = "read") -> dict:
        value = self.client.post_form("/cgi-bin/luci/;stok=" + self.stok + path, data, operation=operation)
        if not isinstance(value, dict):
            raise TPLinkProtocolError("Resposta inválida da API local TP-Link.")
        return value

    def _plain(self, path: str, data: dict) -> dict:
        result = self._request(path, data)
        if result.get("success") is not True:
            raise TPLinkProtocolError("A TP-Link recusou a leitura das chaves de login.")
        return result

    def _encrypted(self, path: str, data: dict, login: bool = False) -> dict:
        if login:
            allowed = (
                path in {"/login?form=login", "/login?form=cloud_login"}
                and data.get("operation") == "login"
                and set(data) in ({"operation", "password"}, {"operation", "token"})
            )
        else:
            paths = {
                *SECTIONS.values(),
                "/admin/status?form=all",
                "/admin/wireless?form=guest&form=guest_2g&form=guest_5g",
            }
            allowed = path in paths and data == {"operation": "read"}
            if data.get("operation") == "write":
                allowed = (
                    getattr(self, "_controls_enabled", False)
                    and path == "/admin/wireless?form=guest&form=guest_2g&form=guest_5g"
                    and set(data)
                    <= {
                        "operation",
                        "guest_access",
                        "guest_isolate",
                        "guest_2g_enable",
                        "guest_2g_ssid",
                        "guest_2g_hidden",
                        "guest_5g_enable",
                        "guest_5g_ssid",
                        "guest_5g_hidden",
                    }
                )
                if getattr(self, "_controls_enabled", False) and path in WRITE_FIELDS:
                    allowed = 1 < len(data) and set(data) <= {"operation", *WRITE_FIELDS[path]}
                if path == "/admin/system?form=reboot":
                    allowed = getattr(self, "_controls_enabled", False) and data == {"operation": "write"}
        if not allowed:
            raise TPLinkProtocolError("Somente autenticação e leitura de estado são permitidas.")
        plaintext = urllib.parse.urlencode(data)
        padder = symmetric_padding.PKCS7(128).padder()
        padded = padder.update(plaintext.encode()) + padder.finalize()
        encryptor = Cipher(algorithms.AES(self.key.encode()), modes.CBC(self.iv.encode())).encryptor()
        cipher_text = base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()
        key_part = f"k={self.key}&i={self.iv}&" if login else ""
        signature_text = f"{key_part}h={self.hash}&s={self.seq + len(cipher_text)}"
        signature = "".join(
            _rsa_encrypt(signature_text[index : index + 53], self.modulus, self.exponent)
            for index in range(0, len(signature_text), 53)
        )
        response = self._request(path, {"sign": signature, "data": cipher_text}, operation=data["operation"])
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

    def read_status(self) -> dict:
        result = self._encrypted("/admin/status?form=all", {"operation": "read"})
        if result.get("success") is not True or not isinstance(result.get("data"), dict):
            raise TPLinkProtocolError("Estado TP-Link indisponível.")
        return result["data"]

    def reboot(self):
        if not getattr(self, "_controls_enabled", False):
            raise TPLinkProtocolError("Controles desativados neste roteador.")
        result = self._encrypted("/admin/system?form=reboot", {"operation": "write"})
        if result.get("success") is not True:
            raise TPLinkProtocolError("O roteador não aceitou a solicitação de reinicialização.")
        return {"accepted": True, "message": "Reinicialização solicitada. Aguarde a queda e o retorno do roteador."}

    def read_guest(self) -> dict:
        result = self._encrypted("/admin/wireless?form=guest&form=guest_2g&form=guest_5g", {"operation": "read"})
        if result.get("success") is not True or not isinstance(result.get("data"), dict):
            raise TPLinkProtocolError("Configuração de convidados indisponível.")
        return result["data"]

    def set_guest(self, enabled: bool) -> dict:
        if not getattr(self, "_controls_enabled", False):
            raise TPLinkProtocolError("Controles desativados neste roteador.")
        current = self.read_guest()
        fields = {
            key: current[key]
            for key in (
                "guest_access",
                "guest_isolate",
                "guest_2g_enable",
                "guest_2g_ssid",
                "guest_2g_hidden",
                "guest_5g_enable",
                "guest_5g_ssid",
                "guest_5g_hidden",
            )
            if key in current
        }

        if not all(key in fields for key in ("guest_2g_enable", "guest_5g_enable", "guest_2g_ssid", "guest_5g_ssid")):
            raise TPLinkProtocolError("O firmware não fornece os campos esperados de convidados.")
        fields["guest_2g_enable"] = fields["guest_5g_enable"] = "on" if enabled else "off"
        result = self._encrypted(
            "/admin/wireless?form=guest&form=guest_2g&form=guest_5g", {"operation": "write", **fields}
        )

        if result.get("success") is not True:
            raise TPLinkProtocolError("O roteador recusou a alteração da rede de convidados.")
        confirmed = self.read_guest()
        if any(confirmed.get(key) != fields[key] for key in ("guest_2g_enable", "guest_5g_enable")):
            raise TPLinkProtocolError("A alteração da rede de convidados não foi confirmada.")
        return {"enabled": enabled}

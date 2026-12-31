from typing import Any

import httpx

from bridge.domain.execeptions.router_error import RouterAuthenticationError, RouterConnectionError, RouterProtocolError
from bridge.domain.models.router import Router


class RouterHttpClient:
    def __init__(self, router: Router, timeout_seconds: float = 5.0) -> None:
        self._controls_enabled = router.controls_enabled
        scheme = "https" if router.use_https else "http"
        host = f"[{router.host}]" if ":" in router.host else router.host

        self._client = httpx.Client(
            base_url=f"{scheme}://{host}:{router.port}",
            timeout=timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            headers={
                "_ResponseFormat": "JSON",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{scheme}://{host}:{router.port}/",
            },
        )

    def __enter__(self) -> "RouterHttpClient":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def get_text(self, path: str) -> str:
        response = self._request("GET", path)

        return response.text

    def get_json(self, path: str) -> dict | list:
        response = self._request("GET", path)

        return self._parse_json(response)

    def post_json(self, path: str, payload: dict) -> dict | list:
        if path not in {"/api/system/user_login_nonce", "/api/system/user_login_proof"}:
            raise RouterProtocolError("POST permitido somente para autenticação Huawei.")
        return self._parse_json(self._request("POST", path, json=payload))

    def post_form(self, path: str, payload: dict, operation: str = "read") -> dict | list:
        import re

        from bridge.infraestructure.adapters.routers.tplink.archerC60.settings import SECTIONS, WRITE_FIELDS

        match = re.fullmatch(r"/cgi-bin/luci/;stok=[\w-]*(/.*)", path)
        endpoint = match[1] if match else ""
        guest_path = "/admin/wireless?form=guest&form=guest_2g&form=guest_5g"
        endpoints = {*SECTIONS.values(), "/admin/status?form=all", guest_path, "/admin/system?form=reboot"}
        endpoints.update(f"/login?form={form}" for form in ("auth", "keys", "login", "cloud_login", "get_eweb_url"))
        if endpoint not in endpoints:
            raise RouterProtocolError("Endpoint TP-Link não permitido.")
        if endpoint in {"/login?form=auth", "/login?form=keys", "/login?form=get_eweb_url"}:
            if payload != {"operation": "read"} or operation != "read":
                raise RouterProtocolError("Operação TP-Link não permitida.")
        elif set(payload) != {"sign", "data"} or not all(isinstance(value, str) for value in payload.values()):
            raise RouterProtocolError("O transporte TP-Link exige um envelope de autenticação ou leitura cifrado.")
        if endpoint == "/admin/system?form=reboot" and operation != "write":
            raise RouterProtocolError("Operação de reinicialização inválida.")
        if operation not in {"read", "login", "write"}:
            raise RouterProtocolError("Operação TP-Link não permitida.")
        if operation == "write" and (
            not self._controls_enabled or endpoint not in {*WRITE_FIELDS, guest_path, "/admin/system?form=reboot"}
        ):
            raise RouterProtocolError("Controles desativados ou operação TP-Link não permitida.")
        return self._parse_json(self._request("POST", path, data=payload))

    def rest_get(self, path: str, username: str, password: str) -> dict | list:
        if path not in {"/rest/system/resource", "/rest/ip/dhcp-server/lease"}:
            raise RouterProtocolError("Recurso REST não permitido.")
        return self._parse_json(self._request("GET", path, auth=httpx.BasicAuth(username, password)))

    def ubus_call(self, session: str, object_name: str, method: str, parameters: dict) -> dict:
        from bridge.domain.execeptions.router_error import RouterCapabilityError

        allowed = {("session", "login"), ("system", "info"), ("system", "board"), ("dhcp", "ipv4leases")}
        if (object_name, method) not in allowed:
            raise RouterProtocolError("Método ubus não permitido.")
        if object_name != "session" and parameters:
            raise RouterProtocolError("A leitura ubus não aceita parâmetros de alteração.")
        data = self._parse_json(
            self._request(
                "POST",
                "/ubus",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "call",
                    "params": [session, object_name, method, parameters],
                },
            )
        )
        result = data.get("result") if isinstance(data, dict) else None
        if not isinstance(result, list) or len(result) < 2 or result[0] != 0 or not isinstance(result[1], dict):
            if object_name == "session":
                raise RouterAuthenticationError("O serviço ubus recusou a autenticação.")
            raise RouterCapabilityError("O método ubus não está disponível ou não foi autorizado.")
        return result[1]

    def write_json(self, path: str, payload: dict) -> dict | list:
        if not self._controls_enabled:
            raise RouterProtocolError("Controles desativados neste roteador.")
        if path not in {
            "/api/ntwk/wlanfilterenhance",
            "/api/app/qosclass_host",
            "/api/system/changedevicename",
            "/api/ntwk/lan_ipaddressreserve",
            "/api/ntwk/WlanGuideBasic",
            "/api/ntwk/guest_network",
            "/api/service/reboot.cgi",
        }:
            raise RouterProtocolError("Controle Huawei não permitido.")
        return self._parse_json(self._request("POST", path, json=payload))

    def reboot_cgi(self):
        if not self._controls_enabled:
            raise RouterProtocolError("Controles desativados neste roteador.")
        body = "[ACT_REBOOT#0,0,0,0,0,0#0,0,0,0,0,0]0,0\r\n"
        return self._request("POST", "/cgi?7", content=body, headers={"Content-Type": "text/plain"}).text

    def write_cgi(self, stack: str, attributes: dict[str, str]) -> str:
        import re

        if not self._controls_enabled:
            raise RouterProtocolError("Controles desativados neste roteador.")
        if (
            not re.fullmatch(r"[0-9]+(?:,[0-9]+){5}", stack)
            or not attributes
            or not set(attributes)
            <= {"Enable", "SSID", "Channel", "AutoChannelEnable", "SSIDAdvertisementEnabled", "X_TP_Bandwidth"}
        ):
            raise RouterProtocolError("Controle CGI não permitido.")
        for key in ("Enable", "AutoChannelEnable", "SSIDAdvertisementEnabled"):
            if key in attributes and attributes[key] not in {"0", "1"}:
                raise RouterProtocolError("Estado Wi-Fi inválido.")
        if "Channel" in attributes and attributes["Channel"] not in {str(i) for i in range(1, 15)}:
            raise RouterProtocolError("Canal Wi-Fi inválido.")
        if "X_TP_Bandwidth" in attributes and attributes["X_TP_Bandwidth"] not in {"Auto", "20M", "40M"}:
            raise RouterProtocolError("Largura Wi-Fi inválida.")
        if "SSID" in attributes:
            ssid = attributes["SSID"]
            if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or any(ord(c) < 32 for c in ssid):
                raise RouterProtocolError("Nome Wi-Fi inválido.")
        body = f"[LAN_WLAN#{stack}#0,0,0,0,0,0]0,{len(attributes)}\r\n"
        body += "".join(f"{key}={value}\r\n" for key, value in attributes.items())
        return self._request("POST", "/cgi?2", content=body, headers={"Content-Type": "text/plain"}).text

    def set_basic_cookie(self, username: str, password: str) -> None:
        import base64

        credential = base64.b64encode(f"{username}:{password}".encode()).decode()
        self._client.cookies.set("Authorization", "Basic " + credential)

    def read_cgi(self, operation: int, body: str) -> str:
        from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_protocol import READS

        allowed = {
            (op, f"[{oid}#0,0,0,0,0,0#0,0,0,0,0,0]0,{len(attrs)}\r\n" + "".join(attr + "\r\n" for attr in attrs))
            for oid, (op, attrs) in READS.items()
        }
        if (operation, body) not in allowed:
            raise RouterProtocolError("Somente consultas CGI predefinidas são permitidas.")
        return self._request("POST", f"/cgi?{operation}", content=body, headers={"Content-Type": "text/plain"}).text

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        if not path.startswith("/") or path.startswith("//"):
            raise RouterProtocolError("O caminho da API do roteador é inválido.")

        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
        except httpx.RequestError:
            raise RouterConnectionError("Não foi possível comunicar com o roteador.") from None
        except httpx.HTTPStatusError as error:
            if error.response.status_code in {401, 403}:
                raise RouterAuthenticationError("O roteador recusou o acesso à API.") from None
            raise RouterProtocolError("O roteador retornou um status HTTP inesperado.") from None

        return response

    @staticmethod
    def _parse_json(response: httpx.Response) -> dict | list:
        try:
            data = response.json()
        except ValueError:
            raise RouterProtocolError("O roteador retornou uma resposta JSON inválida.") from None

        if not isinstance(data, (dict, list)):
            raise RouterProtocolError("A resposta JSON deve ser um objeto ou uma lista.")

        return data

    def close(self) -> None:
        self._client.close()

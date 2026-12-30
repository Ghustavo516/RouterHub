import httpx
import pytest

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterConnectionError, RouterProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient


@pytest.fixture
def router() -> Router:
    return Router(
        id="principal",
        name="Roteador principal",
        brand=RouterBrand.HUAWEI,
        model="AX2",
        host="192.168.3.1",
        username="admin",
        password="senha-de-teste",
    )


def test_get_json_returns_response(router: Router, monkeypatch: pytest.MonkeyPatch) -> None:
    def request(method: str, path: str, **kwargs) -> httpx.Response:
        assert method == "GET"
        assert path == "/api/status"

        return httpx.Response(
            200,
            json={"status": "online"},
            request=httpx.Request(method, f"{router.host}{path}"),
        )

    with RouterHttpClient(router) as client:
        monkeypatch.setattr(client._client, "request", request)

        assert client.get_json("/api/status") == {"status": "online"}


def test_get_json_rejects_invalid_response(router: Router, monkeypatch: pytest.MonkeyPatch) -> None:
    def request(method: str, path: str, **kwargs) -> httpx.Response:
        return httpx.Response(
            200,
            text="resposta inválida",
            request=httpx.Request(method, f"http://{router.host}{path}"),
        )

    with RouterHttpClient(router) as client:
        monkeypatch.setattr(client._client, "request", request)

        with pytest.raises(RouterProtocolError):
            client.get_json("/api/status")


def test_connection_error_is_converted(router: Router, monkeypatch: pytest.MonkeyPatch) -> None:
    def request(method: str, path: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectError("Falha simulada.")

    with RouterHttpClient(router) as client:
        monkeypatch.setattr(client._client, "request", request)

        with pytest.raises(RouterConnectionError):
            client.get_json("/api/status")


@pytest.mark.parametrize("path", ["https://outro-host/status", "//outro-host/status", "api/status"])
def test_rejects_external_or_relative_paths(router: Router, path: str) -> None:
    with RouterHttpClient(router) as client:
        with pytest.raises(RouterProtocolError):
            client.get_json(path)

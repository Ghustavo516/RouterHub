from dataclasses import replace

import httpx
import pytest

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.registry import resolve_driver
from bridge.infraestructure.adapters.routers.router_gateway import RouterGateway


@pytest.fixture
def router():
    return Router("standard", "Standard", RouterBrand.GENERIC, "Any hardware", "localhost", "root", "private")


def test_protocol_selection_is_independent_of_manufacturer(router):
    for brand in RouterBrand:
        assert resolve_driver(replace(router, brand=brand, protocol="openwrt_ubus")).identifier == "openwrt_ubus"
    with pytest.raises(RouterCapabilityError):
        resolve_driver(router)


def test_openwrt_calls_only_login_and_read_methods(router, monkeypatch):
    requests = []

    def request(self, method, path, **kwargs):
        assert method == "POST" and path == "/ubus"
        payload = kwargs["json"]
        requests.append(payload)
        obj, name = payload["params"][1:3]
        data = {
            ("session", "login"): {"ubus_rpc_session": "a" * 32},
            ("system", "info"): {"uptime": 123, "memory": {"total": 1000, "available": 400}},
            ("system", "board"): {"model": "Synthetic", "release": {"version": "24.10"}},
            ("dhcp", "ipv4leases"): {"dhcp_leases": [{"mac": "aa:bb:cc:dd:ee:ff", "ip": "192.168.1.3"}]},
        }[(obj, name)]
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": [0, data]},
            request=httpx.Request(method, "http://localhost/ubus"),
        )

    monkeypatch.setattr(RouterHttpClient, "_request", request)
    metric, devices = RouterGateway().collect(replace(router, protocol="openwrt_ubus"))
    assert metric.uptime_seconds == 123
    assert metric.memory_usage_percent == 60
    assert metric.connected_devices_count is None
    assert metric.dhcp_leases_count == len(devices) == 1
    assert len(requests) == 4


def test_mikrotik_reads_resources_and_leases_without_writes(router, monkeypatch):
    def request(self, method, path, **kwargs):
        assert method == "GET"
        assert isinstance(kwargs["auth"], httpx.BasicAuth)
        result = (
            {
                "uptime": "1w2d3h4m5s",
                "cpu-load": "12",
                "total-memory": "1000",
                "free-memory": "250",
                "version": "7.20",
                "board-name": "Synthetic",
            }
            if path.endswith("resource")
            else [
                {"status": "bound", "mac-address": "aa:bb:cc:dd:ee:ff", "address": "192.168.1.2"},
            ]
        )
        return httpx.Response(200, json=result, request=httpx.Request(method, "http://localhost" + path))

    monkeypatch.setattr(RouterHttpClient, "_request", request)
    metric, devices = RouterGateway().collect(replace(router, brand=RouterBrand.MIKROTIK))
    assert metric.cpu_usage_percent == 12
    assert metric.memory_usage_percent == 75
    assert metric.uptime_seconds == 788645
    assert metric.dhcp_leases_count == len(devices) == 1
    assert metric.connected_devices_count is None


def test_standard_read_adapters_deny_mutation_endpoints(router):
    with RouterHttpClient(router) as client:
        for obj, method in (("uci", "set"), ("system", "reboot"), ("file", "exec")):
            with pytest.raises(RouterProtocolError):
                client.ubus_call("a" * 32, obj, method, {})
        with pytest.raises(RouterProtocolError):
            client.rest_get("/rest/system/reboot", "root", "private")

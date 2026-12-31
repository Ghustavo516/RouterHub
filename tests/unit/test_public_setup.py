import json
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import yaml

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.home_assistant.dashboard import build_dashboard, write_dashboard
from bridge.infraestructure.adapters.mqtt.discovery import supported_sensor_keys
from bridge.infraestructure.adapters.persistence.yaml_router_repository import EnvironmentRouterRepository
from bridge.infraestructure.adapters.routers.discovery import discover_routers
from bridge.infraestructure.adapters.routers.huawei import settings as huawei_settings
from bridge.infraestructure.adapters.routers.tplink.archerC60.settings import C60Settings


def test_numbered_environment_accepts_gaps_and_any_count_without_exposing_password():
    environment = {
        "BRIDGE_READ_ONLY": "false",
        "BRIDGE_ROUTER_1_HOST": "192.0.2.1",
        "BRIDGE_ROUTER_1_USERNAME": "admin",
        "BRIDGE_ROUTER_1_PASSWORD": "first-secret",
        "BRIDGE_ROUTER_1_MODEL": "AX2",
        "BRIDGE_ROUTER_1_BRAND": "huawei",
        "BRIDGE_ROUTER_1_CONTROLS_ENABLED": "true",
        "BRIDGE_ROUTER_7_HOST": "192.0.2.7",
        "BRIDGE_ROUTER_7_USER": "operator",
        "BRIDGE_ROUTER_7_PASSWORD": "seventh-secret",
        "BRIDGE_ROUTER_7_PROTOCOL": "openwrt_ubus",
    }
    repository = EnvironmentRouterRepository(environment)
    routers = repository.list_all()
    assert [router.id for router in routers] == ["router_1", "router_7"]
    assert routers[0].controls_enabled is True
    assert routers[1].controls_enabled is False
    assert routers[1].username == "operator"
    assert "first-secret" not in repr(routers)
    assert "seventh-secret" not in repr(routers)


def test_environment_uses_discovered_model_but_defaults_to_generic():
    environment = {
        "BRIDGE_ROUTER_4_HOST": "192.0.2.4",
        "BRIDGE_ROUTER_4_PASSWORD": "secret",
    }
    discovered = ({"host": "192.0.2.4", "brand": "tp_link", "model": "Archer C60"},)
    router = EnvironmentRouterRepository(environment, discovered).list_all()[0]
    assert router.model == "Archer C60"
    assert router.brand == RouterBrand.TP_LINK
    assert not router.controls_enabled
    unknown = EnvironmentRouterRepository(environment).list_all()[0]
    assert unknown.model == "Desconhecido"


def test_discovery_returns_empty_when_multicast_is_unavailable(monkeypatch):
    def fail(*args):
        raise OSError("No network")

    monkeypatch.setattr("bridge.infraestructure.adapters.routers.discovery.socket.socket", fail)
    assert discover_routers() == ()


def test_dashboard_is_native_and_scales_with_router_count(tmp_path: Path):
    router = Router(
        "one", "Router One", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "secret", controls_enabled=True
    )
    routers = [replace(router, id=f"router_{number}", name=f"Router {number}") for number in range(1, 8)]
    dashboard = build_dashboard(routers)
    assert dashboard["title"] == "Bridge"
    assert dashboard["views"][0]["type"] == "sections"
    assert len(dashboard["views"][0]["sections"]) == 8
    assert len(dashboard["views"][0]["sections"][0]["cards"]) == 1
    clients = dashboard["views"][0]["sections"][7]
    assert clients["column_span"] == 3
    assert clients["cards"][0]["type"] == "custom:bridge-clients-card"
    assert clients["cards"][0]["grid_options"] == {"columns": "full"}
    summary = dashboard["views"][0]["sections"][0]["cards"][0]
    assert summary["entities"][0] == {
        "type": "custom:bridge-status-row",
        "entity": "sensor.bridge_726f757465725f31_status",
    }
    assert any(row.get("name") == "Fabricante" for row in summary["entities"])
    guest_rows = [row for row in summary["entities"] if row.get("type") == "conditional"]
    assert {row["row"]["action_name"] for row in guest_rows} == {"Ativar", "Desativar"}
    assert any(row.get("tap_action", {}).get("data", {}).get("action") == "reboot" for row in summary["entities"])
    assert dashboard["views"][1]["title"] == "Detalhes"
    assert len(dashboard["views"][1]["cards"]) == 7
    detail_rows = dashboard["views"][1]["cards"][0]["entities"]
    assert any(row.get("name") == "SSID 2,4 GHz" for row in detail_rows if isinstance(row, dict))
    actions = [row.get("tap_action", {}).get("data", {}).get("action") for row in detail_rows if isinstance(row, dict)]
    assert "block_device" in actions
    assert "cpu_usage_percent" not in supported_sensor_keys(router)
    path = tmp_path / "dashboard.yaml"
    write_dashboard(routers, path)
    content = path.read_text()
    assert len(yaml.safe_load(content)["views"][0]["sections"]) == 8
    assert "secret" not in content
    assert "custom:bridge-clients-card" in content


def test_ax2_reads_dhcp_and_current_channel_without_writing(monkeypatch):
    router = Router("one", "Router", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "secret")
    responses = {
        huawei_settings.GUIDE: {
            "WifiConfig": [
                {
                    "WifiSsid": "Main",
                    "Channel": 0,
                    "X_Wlan11NBWControl": "40",
                    "BeaconType": "11i",
                    "WpaEncryptionMode": "AES",
                },
                {"WifiSsid": "Main 5G", "Channel": 36, "X_Wlan11NBWControl": "80"},
            ]
        },
        "/api/ntwk/lan_server": {
            "ServerEnable": True,
            "MinIP": "192.0.2.10",
            "MaxIP": "192.0.2.100",
            "DHCPLeaseTime": 3600,
            "DNSServerone": "192.0.2.1",
        },
        "/api/ntwk/lan": {"FristIP": "192.0.2.1"},
        "/api/ntwk/guest_network?type=notshowpassall": [],
    }
    monkeypatch.setattr(huawei_settings, "RouterHttpClient", lambda _router: nullcontext(None))
    monkeypatch.setattr(
        huawei_settings, "_connect", lambda _client, _user, _password, action: action(responses.get, {})
    )
    result = huawei_settings.snapshot(router)
    assert result["dhcp"]["lease_minutes"] == 60
    assert result["dhcp"]["dns_primary"] == "192.0.2.1"
    assert result["wifi_2g"]["channel"] == "auto"
    assert result["wifi_2g"]["security"] == "WPA2-PSK/AES"
    assert result["wifi_5g"]["channel"] == "36"


def test_c60_security_snapshot_excludes_wireless_passwords():
    class Session:
        def _encrypted(self, path, payload):
            assert payload == {"operation": "read"}
            if "wireless_" in path:
                return {
                    "success": True,
                    "data": {
                        "ssid": "Test",
                        "enable": "on",
                        "hidden": "off",
                        "encryption": "psk",
                        "psk_version": "rsn",
                        "psk_cipher": "aes",
                        "psk_key": "private",
                    },
                }
            return {"success": True, "data": {}}

        def read_guest(self):
            return {}

    result = C60Settings(Session()).snapshot()
    assert result["wifi_2g"]["security"] == "WPA2-PSK/AES"
    assert result["wifi_2g"]["enabled"] == "on"
    assert "private" not in str(result)


def test_dashboard_uses_existing_home_assistant_entity_ids(tmp_path: Path):
    router = Router("one", "Router One", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "secret")
    registry = tmp_path / "core.entity_registry"
    registry.write_text(
        json.dumps(
            {
                "data": {
                    "entities": [
                        {
                            "platform": "mqtt",
                            "unique_id": f"bridge_{router.id.encode().hex()}_model",
                            "entity_id": "sensor.router_one_model",
                        }
                    ]
                }
            }
        )
    )
    path = tmp_path / "dashboard.yaml"
    write_dashboard([router], path, registry)
    summary = yaml.safe_load(path.read_text())["views"][0]["sections"][0]["cards"][0]
    assert any(row["entity"] == "sensor.router_one_model" for row in summary["entities"])
    assert any(row["entity"] == "sensor.bridge_6f6e65_status" for row in summary["entities"])

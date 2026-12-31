import json
from datetime import UTC, datetime
from unittest.mock import Mock

from bridge.application.usecases.track_network import TrackNetwork
from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.models.network_device import NetworkDevice
from bridge.domain.models.network_metric import NetworkMetric
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.mqtt.publisher import MqttPublisher
from bridge.infraestructure.adapters.persistence.sqlite_history_store import SqliteHistoryStore


def test_online_topic_contains_only_confirmed_clients_and_router(tmp_path):
    store = SqliteHistoryStore(tmp_path / "history.sqlite3")
    try:
        router = Router("test", "Router", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "private")
        metric = NetworkMetric("test", RouterStatus.ONLINE, datetime.now(UTC), connected_devices_count=1)
        devices = (
            NetworkDevice("AA:BB:CC:DD:EE:01", "Online", "192.0.2.10", active=True),
            NetworkDevice("AA:BB:CC:DD:EE:02", "Offline", "192.0.2.11", active=False),
        )
        client = Mock()
        publisher = MqttPublisher(client, TrackNetwork(store))
        publisher.publish(router, metric, devices)
        publications = dict(call.args for call in client.publish.call_args_list)
        online = json.loads(publications[f"bridge/{router.id.encode().hex()}/online"])
        assert online["count"] == 1
        assert online["clients"][0]["name"] == "Online"
        assert online["clients"][0]["router"] == "Router"
        assert online["clients"][0]["connected_since"]
        assert "Offline" not in json.dumps(online)
        assert "private" not in json.dumps(publications)
    finally:
        store.close()


def test_dhcp_only_router_does_not_claim_online_presence(tmp_path):
    store = SqliteHistoryStore(tmp_path / "history.sqlite3")
    try:
        router = Router("test", "Router", RouterBrand.TP_LINK, "TL-WR849N", "192.0.2.1", "admin", "private")
        metric = NetworkMetric("test", RouterStatus.ONLINE, datetime.now(UTC), dhcp_leases_count=1)
        client = Mock()
        MqttPublisher(client, TrackNetwork(store)).publish(router, metric, (NetworkDevice("AA:BB:CC:DD:EE:01"),))
        publications = dict(call.args for call in client.publish.call_args_list)
        online = json.loads(publications[f"bridge/{router.id.encode().hex()}/online"])
        assert online == {"count": None, "clients": [], "truncated": False, "supported": False}
    finally:
        store.close()


def test_settings_publish_only_allowed_network_fields():
    router = Router("test", "Router", RouterBrand.TP_LINK, "Archer C60", "192.0.2.1", "admin", "private")
    client = Mock()
    MqttPublisher(client).publish_settings(
        router,
        {
            "wifi_2g": {"ssid": "Network", "channel": "6", "password": "must-not-publish"},
            "guest": {"ssid": "Guest Network"},
            "dhcp": {"enabled": "on", "start": "192.0.2.100", "dns_primary": "1.1.1.1", "secret": "no"},
        },
    )
    topic, payload = client.publish.call_args.args
    assert topic == "bridge/74657374/settings"
    assert json.loads(payload)["dns_primary"] == "1.1.1.1"
    assert json.loads(payload)["channel_2g"] == "6"
    assert json.loads(payload)["guest_ssid"] == "Guest Network"
    assert "must-not-publish" not in payload
    assert "secret" not in payload


def test_online_topic_keeps_every_confirmed_client(tmp_path):
    store = SqliteHistoryStore(tmp_path / "history.sqlite3")
    try:
        router = Router("test", "Router", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "private")
        metric = NetworkMetric("test", RouterStatus.ONLINE, datetime.now(UTC), connected_devices_count=51)
        devices = tuple(
            NetworkDevice(f"AA:BB:CC:DD:EE:{number:02X}", f"Client {number}", active=True) for number in range(51)
        )
        client = Mock()
        MqttPublisher(client, TrackNetwork(store)).publish(router, metric, devices)
        publications = dict(call.args for call in client.publish.call_args_list)
        online = json.loads(publications["bridge/74657374/online"])
        assert online["count"] == 51
        assert len(online["clients"]) == 51
        assert online["truncated"] is False
    finally:
        store.close()


def test_unsupported_sensors_are_removed_and_offline_metadata_stays_visible():
    router = Router("test", "Router", RouterBrand.HUAWEI, "AX2", "192.0.2.1", "admin", "private")
    client = Mock()
    publisher = MqttPublisher(client)
    publisher.publish_discovery(router)
    publications = dict(call.args for call in client.publish.call_args_list)
    assert publications["homeassistant/sensor/bridge_74657374/cpu_usage_percent/config"] == ""
    assert json.loads(publications["homeassistant/sensor/bridge_74657374/dhcp_enabled/config"])["name"]
    publisher.unavailable(router)
    publications = dict(call.args for call in client.publish.call_args_list)
    state = json.loads(publications["bridge/74657374/state"])
    assert state["status"] == "offline"
    assert state["manufacturer"] == "huawei"
    assert state["local_ip_address"] == "192.0.2.1"

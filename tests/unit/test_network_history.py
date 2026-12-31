from dataclasses import replace
from unittest.mock import Mock

import pytest

from bridge.application.usecases.track_network import TrackNetwork
from bridge.domain.models.network_device import NetworkDevice
from bridge.infraestructure.adapters.persistence.sqlite_history_store import SqliteHistoryStore


@pytest.fixture
def history(tmp_path):
    store = SqliteHistoryStore(tmp_path / "history.sqlite3")
    tracker = TrackNetwork(store, clock=lambda: "2026-12-30T20:00:00+00:00")
    yield tracker
    store.close()


def test_presence_new_clients_changes_and_empty_active_list(history):
    first = NetworkDevice("aa:bb:cc:dd:ee:ff", name="Notebook", ip_address="192.168.1.2", active=True)
    history.record("r", (first,), uptime=100, active_list=True)
    assert history.snapshot("r")["events"][0]["kind"] == "baseline_client"
    changed = replace(first, name="Desktop", ip_address="192.168.1.3")
    history.record("r", (changed,), uptime=120, active_list=True)
    kinds = {event["kind"] for event in history.snapshot("r")["events"]}
    assert {"changed_name", "changed_ip_address"} <= kinds
    history.record("r", (), active_list=True)
    assert history.snapshot("r")["devices"][0]["presence"] == "absent"
    history.record("r", (changed,), active_list=True)
    assert history.snapshot("r")["events"][0]["kind"] == "client_returned"
    second = replace(first, mac_address="11:22:33:44:55:66")
    history.record("r", (changed, second), active_list=True)
    assert history.snapshot("r")["events"][0]["kind"] == "new_client"


def test_failed_collection_does_not_invent_client_departures(history):
    device = NetworkDevice("aa:bb:cc:dd:ee:ff", active=True)
    history.record("r", (device,), active_list=True)
    history.record("r", reachable=False)
    snapshot = history.snapshot("r")
    assert snapshot["stale"] is True
    assert snapshot["devices"][0]["presence"] == "present"
    assert snapshot["events"][0]["kind"] == "router_offline"
    history.record("r", reachable=True)
    assert history.snapshot("r")["events"][0]["kind"] == "router_online"


def test_dhcp_is_observation_not_online_presence(history):
    device = NetworkDevice("aa:bb:cc:dd:ee:ff", connection_type="dhcp_lease")
    history.record("r", (device,))
    history.record("r", ())
    assert history.snapshot("r")["devices"][0]["presence"] == "observed"
    assert all(event["kind"] != "client_left" for event in history.snapshot("r")["events"])


def test_approval_survives_restart_and_updates_without_network(history, tmp_path):
    device = NetworkDevice("aa:bb:cc:dd:ee:ff", active=True)
    history.record("r", (device,))
    assert history.approve("r", device.mac_address.lower(), True)["unapproved_count"] == 0
    history.record("r", (device,))
    reopened = SqliteHistoryStore(tmp_path / "history.sqlite3")
    try:
        snapshot = TrackNetwork(reopened).snapshot("r")
        assert snapshot["devices"][0]["approved"] is True
    finally:
        reopened.close()
    with pytest.raises(ValueError):
        history.approve("r", device.mac_address, "true")
    with pytest.raises(ValueError):
        history.approve("other-router", device.mac_address, True)


def test_audit_bounded_retention_and_uptime_reset(history):
    history.record("r", (), uptime=500)
    history.record("r", (), uptime=10)
    assert history.snapshot("r")["events"][0]["kind"] == "uptime_reset"
    for _ in range(505):
        history.audit("r", "block_device", True)
    assert len(history.store.events("r", 500)) == 500
    assert history.snapshot("r")["events"][0]["action"] == "block_device"


def test_events_are_non_retained_and_discovery_only_has_router_devices(history):
    from bridge.domain.enums.router_brand import RouterBrand
    from bridge.domain.models.router import Router
    from bridge.infraestructure.adapters.mqtt.publisher import MqttPublisher

    router = Router("r", "Router", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "private")
    client = Mock()
    publisher = MqttPublisher(client, history)
    publisher.publish_catalog((router,))
    client.reset_mock()
    history.record("r", (), reachable=False)
    history.record("r", (), reachable=True)
    publisher.publish_history(router)
    calls = [call for call in client.publish.call_args_list if call.args[0].endswith("/events")]
    assert len(calls) == 1
    assert calls[0].kwargs == {"retain": False}
    assert "private" not in str(client.publish.call_args_list)


def test_ip_conflict_ignores_leases_and_logs_resolution(history):
    first = NetworkDevice("aa:bb:cc:dd:ee:ff", ip_address="192.168.1.2", active=True)
    second = replace(first, mac_address="11:22:33:44:55:66")
    history.record("r", (first, second), active_list=True)
    assert history.snapshot("r")["ip_conflicts"] == ["192.168.1.2"]
    history.record("r", (first,), active_list=True)
    assert history.snapshot("r")["ip_conflicts"] == []
    assert history.snapshot("r")["events"][0]["kind"] == "ip_conflict_resolved"
    history.record("lease-router", (replace(first, active=None), replace(second, active=None)))
    assert history.snapshot("lease-router")["ip_conflicts"] == []


def test_signed_approval_bypasses_firmware_and_global_write_lock(history, monkeypatch):
    import hashlib
    import hmac
    import json
    import time
    from types import SimpleNamespace

    from bridge.domain.enums.router_brand import RouterBrand
    from bridge.domain.models.router import Router
    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    router = Router("r", "Router", RouterBrand.TP_LINK, "Archer C60", "localhost", "admin", "private")
    monkeypatch.setenv("BRIDGE_SUSPEND_MODELS", "Archer C60")
    device = NetworkDevice("aa:bb:cc:dd:ee:ff")
    history.record("r", (device,))
    repository, gateway, control, publisher, client = Mock(), Mock(), Mock(), Mock(), Mock()
    repository.list_all.return_value = (router,)
    client.control_key = b"synthetic-key"
    subscriber = MqttSubscriber(repository, control, gateway, publisher, client, tracker=history)
    command = {
        "action": "approve_device",
        "parameters": {"mac": device.mac_address, "approved": True},
        "timestamp": int(time.time()),
        "nonce": "a" * 32,
    }
    encoded = json.dumps(command, sort_keys=True, separators=(",", ":")).encode()
    command["signature"] = hmac.new(client.control_key, encoded, hashlib.sha256).hexdigest()
    message = SimpleNamespace(topic="bridge/72/command", payload=json.dumps(command).encode(), retain=False, dup=False)
    subscriber.on_message(None, None, message)
    subscriber.process_pending()
    assert history.snapshot("r")["unapproved_count"] == 0
    gateway.collect.assert_not_called()
    control.execute.assert_not_called()
    publisher.publish_history.assert_called_once_with(router)
    # Replay and unsigned approval cannot undo the approved state.
    command["parameters"]["approved"] = False
    message.payload = json.dumps(command).encode()
    subscriber.on_message(None, None, message)
    subscriber.process_pending()
    assert history.snapshot("r")["unapproved_count"] == 0

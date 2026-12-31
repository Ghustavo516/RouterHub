from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from bridge.application.usecases.control_router import ControlRouter
from bridge.application.usecases.schedule_operations import ScheduleOperations
from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterConnectionError, RouterProtocolError
from bridge.domain.models.administration import validate_settings
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.diagnostics import network_diagnostics as diagnostic_module
from bridge.infraestructure.adapters.diagnostics.network_diagnostics import LocalNetworkDiagnostics
from bridge.infraestructure.adapters.persistence.sqlite_history_store import SqliteHistoryStore
from bridge.infraestructure.adapters.persistence.sqlite_operation_store import SqliteOperationStore
from bridge.infraestructure.adapters.routers.tplink.archerC60.protocol import TPLinkLuciSession
from bridge.infraestructure.adapters.routers.tplink.archerC60.settings import SECTIONS, C60Settings


def settings_session():
    session = Mock()
    session._controls_enabled = True
    records = {
        SECTIONS["wifi_2g"]: {
            "ssid": "Old",
            "enable": "on",
            "hidden": "off",
            "channel": "auto",
            "htmode": "20",
            "psk_key": "synthetic-wireless-password",
            "txpower": "high",
            "encryption": "psk",
            "unexpected": "must not be written",
        },
        SECTIONS["dhcp"]: {
            "enable": "on",
            "ipaddr_start": "192.168.1.100",
            "ipaddr_end": "192.168.1.200",
            "leasetime": "120",
            "gateway": "192.168.1.1",
            "pri_dns": "",
            "snd_dns": "",
        },
        SECTIONS["lan"]: {"ipaddr": "192.168.1.1", "netmask": "255.255.255.0"},
        SECTIONS["region"]: {"capability": {"channel_2g": [1, 6, 11], "htmode_2g": [20, 40]}},
    }
    writes = []

    def exchange(path, payload):
        if payload["operation"] == "write":
            writes.append((path, deepcopy(payload)))
            records[path].update({key: value for key, value in payload.items() if key != "operation"})
            return {"success": True}
        if path not in records:
            return {"success": False}
        return {"success": True, "data": deepcopy(records[path])}

    session._encrypted.side_effect = exchange
    return C60Settings(session), records, writes


def test_wifi_patch_preserves_security_and_never_exports_password():
    api, records, writes = settings_session()
    assert "psk_key" not in str(api.snapshot())
    result = api.configure("configure_wifi", {"band": "2g", "settings": {"ssid": "New", "channel": 6}})
    assert result["confirmed"]
    assert writes[0][1]["psk_key"] == "synthetic-wireless-password"
    assert writes[0][1]["encryption"] == "psk"
    assert "unexpected" not in writes[0][1]
    assert records[SECTIONS["wifi_2g"]]["ssid"] == "New"
    with pytest.raises(RouterCapabilityError):
        api.configure("configure_wifi", {"band": "2g", "settings": {"channel": 13}})
    assert len(writes) == 1


def test_wifi_masked_password_and_disabled_controls_never_write():
    api, records, writes = settings_session()
    records[SECTIONS["wifi_2g"]]["psk_key"] = "********"
    with pytest.raises(RouterCapabilityError):
        api.configure("configure_wifi", {"band": "2g", "settings": {"ssid": "New"}})
    api.session._controls_enabled = False
    with pytest.raises(RouterCapabilityError):
        api.configure("configure_wifi", {"band": "2g", "settings": {"ssid": "New"}})
    assert writes == []


def test_dhcp_validates_subnet_gateway_pool_and_confirms_dns():
    api, _, writes = settings_session()
    for settings in ({"start": "192.168.2.2"}, {"start": "192.168.1.1"}, {"gateway": "192.168.2.1"}):
        with pytest.raises(RouterCapabilityError):
            api.configure("configure_dhcp", {"settings": settings})
    assert writes == []
    assert api.configure("configure_dhcp", {"settings": {"dns_primary": "1.1.1.1"}})["confirmed"]
    assert writes[0][1]["ipaddr_start"] == "192.168.1.100"
    assert writes[0][1]["pri_dns"] == "1.1.1.1"


@pytest.mark.parametrize(
    "action,parameters",
    [
        ("configure_wifi", {"band": "6g", "settings": {"ssid": "test"}}),
        ("configure_wifi", {"band": "2g", "settings": {"ssid": "x" * 33}}),
        ("configure_wifi", {"band": "2g", "settings": {"enabled": "true"}}),
        ("configure_wifi", {"band": "2g", "settings": {"channel": True}}),
        ("configure_wifi", {"band": "2g", "settings": {"password": "not allowed"}}),
        ("configure_dhcp", {"settings": {"lease_minutes": -1}}),
        ("configure_dhcp", {"settings": {"dns_primary": "127.0.0.1"}}),
        ("configure_dhcp", {"settings": {"start": "192.168.1.200", "end": "192.168.1.100"}}),
    ],
)
def test_invalid_settings_rejected_before_transport(action, parameters):
    with pytest.raises(ValueError):
        validate_settings(action, parameters)


def test_reboot_disabled_and_acceptance_is_not_completion():
    session = object.__new__(TPLinkLuciSession)
    session._controls_enabled = False
    session._encrypted = Mock(return_value={"success": True})
    with pytest.raises(RouterProtocolError):
        session.reboot()
    session._encrypted.assert_not_called()
    session._controls_enabled = True
    assert session.reboot()["accepted"] is True
    session._encrypted.assert_called_once_with("/admin/system?form=reboot", {"operation": "write"})


@pytest.fixture
def scheduler(tmp_path):
    history = SqliteHistoryStore(tmp_path / "db.sqlite3")
    store = SqliteOperationStore(history.connection)
    repository, gateway, publisher = Mock(), Mock(), Mock()
    router = Router(
        "r", "Router", RouterBrand.TP_LINK, "Archer C60", "localhost", "admin", "private", controls_enabled=True
    )
    repository.find_by_id.return_value = router
    controls = ControlRouter(repository, gateway)
    now = {"value": datetime(2026, 12, 30, 12, 0, tzinfo=UTC)}
    usecase = ScheduleOperations(store, controls, repository, publisher, clock=lambda: now["value"])
    yield usecase, now, gateway, repository, history
    history.close()


def test_schedule_executes_once_and_can_be_cancelled(scheduler):
    usecase, now, gateway, _, _ = scheduler
    when = (now["value"] + timedelta(minutes=2)).isoformat()
    first = usecase.create("r", "set_guest_network", {"enabled": False}, when)
    second = usecase.create("r", "set_guest_network", {"enabled": True}, when)
    usecase.cancel("r", second)
    usecase.tick()
    gateway.execute.assert_not_called()
    now["value"] += timedelta(minutes=3)
    usecase.tick()
    usecase.tick()
    gateway.execute.assert_called_once()
    statuses = {operation["id"]: operation["status"] for operation in usecase.store.list("r")}
    assert statuses[first] == "succeeded"
    assert statuses[second] == "cancelled"


def test_schedule_expiry_failure_and_write_permission_revalidation(scheduler):
    usecase, now, gateway, repository, _ = scheduler
    when = (now["value"] + timedelta(minutes=2)).isoformat()
    usecase.create("r", "set_guest_network", {"enabled": False}, when)
    now["value"] += timedelta(minutes=8)
    usecase.tick()
    gateway.execute.assert_not_called()
    assert usecase.store.list("r")[0]["status"] == "expired"
    when = (now["value"] + timedelta(minutes=2)).isoformat()
    identifier = usecase.create("r", "set_guest_network", {"enabled": False}, when)
    repository.find_by_id.return_value = replace(repository.find_by_id.return_value, controls_enabled=False)
    now["value"] += timedelta(minutes=3)
    usecase.tick()
    assert next(op for op in usecase.store.list("r") if op["id"] == identifier)["status"] == "failed"
    gateway.execute.assert_not_called()


def test_schedule_rejects_unsupported_and_destructive_actions(scheduler):
    usecase, now, gateway, _, _ = scheduler
    when = (now["value"] + timedelta(minutes=2)).isoformat()
    for action, parameters in (
        ("reboot", {"confirmation": "REINICIAR"}),
        ("block_device", {"mac": "bad"}),
        ("set_wifi_enabled", {"enabled": True}),
    ):
        with pytest.raises((ValueError, RouterCapabilityError)):
            usecase.create("r", action, parameters, when)
    with pytest.raises(ValueError):
        usecase.create("r", "set_guest_network", {"enabled": False}, "2026-12-30T12:02:00")
    gateway.execute.assert_not_called()


def test_interrupted_schedule_is_not_reexecuted(scheduler):
    usecase, now, gateway, _, history = scheduler
    when = (now["value"] + timedelta(minutes=2)).isoformat()
    usecase.create("r", "set_guest_network", {"enabled": True}, when)
    now["value"] += timedelta(minutes=3)
    assert len(usecase.store.due(now["value"].isoformat())) == 1
    usecase.store = SqliteOperationStore(history.connection)
    usecase.tick()
    gateway.execute.assert_not_called()
    assert usecase.store.list("r")[0]["status"] == "interrupted"


def test_failed_schedule_not_retried(scheduler):
    usecase, now, gateway, _, _ = scheduler
    usecase.create("r", "set_guest_network", {"enabled": True}, (now["value"] + timedelta(minutes=2)).isoformat())
    gateway.execute.side_effect = RouterConnectionError()
    now["value"] += timedelta(minutes=3)
    usecase.tick()
    usecase.tick()
    gateway.execute.assert_called_once()
    assert usecase.store.list("r")[0]["status"] == "failed"


def test_diagnostics_failures_and_target_validation(monkeypatch):
    router = Router("r", "Router", RouterBrand.TP_LINK, "Archer C60", "localhost", "admin", "private")
    monkeypatch.setattr(diagnostic_module.socket, "create_connection", Mock(side_effect=OSError))
    assert LocalNetworkDiagnostics().execute(router, "tcp")["failed_percent"] == 100
    with pytest.raises(ValueError):
        LocalNetworkDiagnostics().execute(router, "shell")
    monkeypatch.setattr(diagnostic_module.shutil, "which", lambda name: "/bin/" + name)
    run = Mock(return_value=Mock(returncode=0, stdout="synthetic", stderr=""))
    monkeypatch.setattr(diagnostic_module.subprocess, "run", run)
    assert LocalNetworkDiagnostics().execute(router, "ping")["completed"]
    assert run.call_args.args[0][-1] == "localhost"
    assert "shell" not in run.call_args.kwargs
    with pytest.raises(ValueError):
        LocalNetworkDiagnostics().execute(replace(router, host="bad;command"), "ping")


def test_wr849n_configuration_checks_region_and_reads_back():
    from bridge.infraestructure.adapters.routers.tplink.wr849n.settings import WR849NSettings

    radio = {
        "_stack": "1,0,0,0,0,0",
        "SSID": "1",
        "Enable": "1",
        "X_TP_Band": "2.4GHz",
        "Channel": "6",
        "AutoChannelEnable": "0",
        "PossibleChannels": "1-11",
        "SSIDAdvertisementEnabled": "1",
        "X_TP_Bandwidth": "20M",
    }
    session, client = Mock(), Mock()
    session.read.side_effect = lambda *args, **kwargs: (deepcopy(radio),)

    def write(stack, fields):
        radio.update(fields)
        return "[error]0\n"

    client.write_cgi.side_effect = write
    settings = WR849NSettings(session, client)
    assert settings.snapshot()["wifi_2g"]["ssid"] == "1"
    with pytest.raises(RouterCapabilityError):
        settings.configure({"band": "2g", "settings": {"channel": 13}})
    client.write_cgi.assert_not_called()
    assert settings.configure({"band": "2g", "settings": {"ssid": "New", "hidden": True, "channel": 11}})["confirmed"]
    assert radio["SSIDAdvertisementEnabled"] == "0"
    assert radio["Channel"] == "11"


def test_raw_reboot_cannot_bypass_http_control_lock():
    from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient

    router = Router("r", "Router", RouterBrand.TP_LINK, "Archer C60", "localhost", "admin", "private")
    with RouterHttpClient(router) as client:
        for operation, payload in (
            ("read", {"operation": "write"}),
            ("read", {"sign": "x", "data": "y"}),
            ("write", {"sign": "x", "data": "y"}),
        ):
            with pytest.raises(RouterProtocolError):
                client.post_form("/cgi-bin/luci/;stok=abc/admin/system?form=reboot", payload, operation=operation)


def test_accepted_reboot_is_not_followed_by_immediate_collection():
    import hashlib
    import hmac
    import json
    import time
    from types import SimpleNamespace

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    router = Router(
        "r", "Router", RouterBrand.TP_LINK, "Archer C60", "localhost", "admin", "private", controls_enabled=True
    )
    repo, controls, gateway, publisher, client = Mock(), Mock(), Mock(), Mock(), Mock()
    repo.list_all.return_value = (router,)
    controls.execute.return_value = {"accepted": True}
    client.control_key = b"synthetic"
    command = {
        "action": "reboot",
        "parameters": {"confirmation": "REINICIAR"},
        "timestamp": int(time.time()),
        "nonce": "b" * 32,
    }
    encoded = json.dumps(command, sort_keys=True, separators=(",", ":")).encode()
    command["signature"] = hmac.new(client.control_key, encoded, hashlib.sha256).hexdigest()
    subscriber = MqttSubscriber(repo, controls, gateway, publisher, client)
    subscriber.on_message(
        None,
        None,
        SimpleNamespace(topic="bridge/72/command", payload=json.dumps(command).encode(), retain=False, dup=False),
    )
    subscriber.process_pending()
    gateway.collect.assert_not_called()
    result = json.loads(client.publish.call_args.args[1])
    assert result["data"]["accepted"] is True
    assert result["success"] is True


def test_ax2_wifi_payload_preserves_other_band_and_existing_credentials(monkeypatch):
    import base64

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    from bridge.infraestructure.adapters.routers.huawei import settings

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_numbers()
    radio = {
        "ID": "radio.1",
        "WifiSsid": "Old",
        "WifiSsidEnable": True,
        "Channel": 0,
        "WMMEnable": True,
        "X_Wlan11NBWControl": "20_40",
        "WlanStandard": "ax",
        "X_Wlan11NGIControl": "auto",
        "BeaconType": "11i",
        "WpaEncryptionMode": "AES",
        "WpaPreSharedKey": "synthetic-password",
        "WifiHideBroadcast": False,
    }
    guide = {"WifiConfig": [deepcopy(radio), dict(radio, ID="radio.2", WifiSsid="Other band")], "DbhoEnable": False}
    writes = []

    def request(path, payload=None):
        if path == "/api/system/encpubkey":
            return {"EncpubkeyN": format(public.n, "x"), "EncpubkeyE": format(public.e, "x")}
        if payload is not None:
            writes.append(deepcopy(payload))
            guide["WifiConfig"][0]["WifiSsid"] = payload["data"]["config2g"]["ssid"]
            guide["WifiConfig"][1]["WifiSsid"] = payload["data"]["config5g"]["ssid"]
            return {"errcode": 0}
        return deepcopy(guide)

    monkeypatch.setattr(settings, "_control", lambda router, operation: operation(request, {"csrf_token": "synthetic"}))
    router = Router("r", "Router", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "private", controls_enabled=True)
    assert settings.configure(router, {"band": "2g", "settings": {"ssid": "New"}})["confirmed"]
    data = writes[0]["data"]
    assert data["config5g"]["ssid"] == "Other band"
    assert data["config5g"]["beacontype"] == "11i"
    assert "synthetic-password" not in str(writes)
    encrypted = bytes.fromhex(data["config2g"]["wpakey"])
    preserved = key.decrypt(
        encrypted, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None)
    )
    assert base64.b64decode(preserved) == b"synthetic-password"
    guide["DbhoEnable"] = True
    with pytest.raises(RouterCapabilityError):
        settings.configure(router, {"band": "2g", "settings": {"ssid": "Another"}})
    assert len(writes) == 1

    assert settings.configure(router, {"band": "2g", "settings": {"ssid": "Unified"}}, both=True)["confirmed"]
    assert [radio["WifiSsid"] for radio in guide["WifiConfig"]] == ["Unified", "Unified"]


def test_reboot_all_queues_three_and_waits_for_observed_return(scheduler):
    from bridge.application.usecases.track_network import TrackNetwork

    usecase, now, gateway, repository, history = scheduler
    routers = (
        Router("principal", "AX2", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "private", controls_enabled=True),
        Router(
            "secondary",
            "C60",
            RouterBrand.TP_LINK,
            "Archer C60",
            "localhost",
            "admin",
            "private",
            controls_enabled=True,
        ),
        Router("third", "WR", RouterBrand.TP_LINK, "TL-WR849N", "localhost", "admin", "private", controls_enabled=True),
    )
    repository.list_all.return_value = routers
    repository.find_by_id.side_effect = lambda identifier: next((r for r in routers if r.id == identifier), None)
    tracker = TrackNetwork(history, clock=lambda: now["value"].isoformat())
    usecase.tracker = tracker
    for router in routers:
        tracker.record(router.id, (), uptime=100)
    gateway.execute.return_value = {"accepted": True}
    with pytest.raises(ValueError):
        usecase.reboot_all("yes")
    assert usecase.reboot_all("REINICIAR TODOS")["queued"] is True
    gateway.execute.assert_not_called()
    now["value"] += timedelta(seconds=5)
    usecase.tick()
    assert gateway.execute.call_count == 3
    assert gateway.execute.call_args_list[-1].args[0].id == "principal"
    assert all(usecase.store.list(router.id)[0]["status"] == "accepted" for router in routers)
    now["value"] += timedelta(seconds=5)
    tracker.record("secondary", reachable=False)
    now["value"] += timedelta(seconds=10)
    tracker.record("secondary", (), uptime=3)
    usecase.tick()
    assert usecase.store.list("secondary")[0]["status"] == "succeeded"
    assert usecase.store.list("third")[0]["status"] == "accepted"
    now["value"] += timedelta(minutes=11)
    usecase.tick()
    assert usecase.store.list("third")[0]["status"] == "unconfirmed"
    assert gateway.execute.call_count == 3


def test_reboot_all_rejects_entire_group_if_one_router_locked(scheduler):
    usecase, _, gateway, repository, _ = scheduler
    first = repository.find_by_id.return_value
    locked = replace(first, id="locked", controls_enabled=False)
    repository.list_all.return_value = (first, locked)
    repository.find_by_id.side_effect = lambda identifier: first if identifier == first.id else locked
    with pytest.raises(RouterCapabilityError):
        usecase.reboot_all("REINICIAR TODOS")
    assert usecase.store.list(first.id) == []
    gateway.execute.assert_not_called()


def test_individual_reboot_for_each_model_and_wr_cgi_lock(monkeypatch):
    from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
    from bridge.infraestructure.adapters.routers.huawei import controls as huawei_controls

    for brand, model in (
        (RouterBrand.HUAWEI, "AX2"),
        (RouterBrand.TP_LINK, "Archer C60"),
        (RouterBrand.TP_LINK, "TL-WR849N"),
    ):
        router = Router("r", "Router", brand, model, "localhost", "admin", "private", controls_enabled=True)
        repository, gateway = Mock(), Mock()
        repository.find_by_id.return_value = router
        ControlRouter(repository, gateway).execute("r", "reboot", {"confirmation": "REINICIAR"})
        gateway.execute.assert_called_once_with(router, "reboot", {"confirmation": "REINICIAR"})
    disabled = replace(router, controls_enabled=False)
    with RouterHttpClient(disabled) as client, pytest.raises(RouterProtocolError):
        client.reboot_cgi()
    request = Mock(return_value={"errcode": 0})
    monkeypatch.setattr(
        huawei_controls, "_control", lambda router, operation: operation(request, {"csrf_token": "fake"})
    )
    assert huawei_controls.reboot(router)["accepted"] is True
    request.assert_called_once_with("/api/service/reboot.cgi", {"csrf": {"csrf_token": "fake"}})


def test_reboot_retry_returns_same_operation_without_duplicate(scheduler):
    usecase, _, gateway, _, _ = scheduler
    first = usecase.reboot_one("r", "REINICIAR")
    second = usecase.reboot_one("r", "REINICIAR")
    assert first["ids"] == second["ids"]
    assert len(usecase.store.list("r")) == 1
    gateway.execute.assert_not_called()

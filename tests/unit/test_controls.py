from copy import deepcopy
from dataclasses import replace
from unittest.mock import Mock

import pytest

from bridge.application.usecases.control_router import ControlRouter
from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterCapabilityError, RouterProtocolError
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.huawei import controls as huawei_controls
from bridge.infraestructure.adapters.routers.router_control_gateway import RouterControlGateway
from bridge.infraestructure.adapters.routers.tplink.archerC60.protocol import TPLinkLuciSession


@pytest.fixture
def router():
    return Router("ax2", "Test", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "secret")


def test_disabled_control_rejected_before_gateway(router):
    repository, gateway = Mock(), Mock()
    repository.find_by_id.return_value = router
    with pytest.raises(RouterCapabilityError):
        ControlRouter(repository, gateway).execute(router.id, "block_device", {"mac": "aa:bb:cc:dd:ee:ff"})
    gateway.execute.assert_not_called()
    with pytest.raises(RouterCapabilityError):
        RouterControlGateway().execute(router, "block_device", {"mac": "aa:bb:cc:dd:ee:ff"})


@pytest.mark.parametrize(
    "action,parameters",
    [
        ("reboot", {}),
        ("block_device", {"mac": "invalid"}),
        ("limit_bandwidth", {"mac": "aa:bb:cc:dd:ee:ff", "upload_kbps": True, "download_kbps": 1}),
        ("reserve_ip_address", {"mac": "aa:bb:cc:dd:ee:ff", "ip": "127.0.0.1"}),
        ("rename_device", {"mac": "aa:bb:cc:dd:ee:ff", "name": "\n"}),
        ("set_guest_network", {"enabled": "true"}),
    ],
)
def test_invalid_commands_never_reach_gateway(router, action, parameters):
    repository, gateway = Mock(), Mock()
    repository.find_by_id.return_value = replace(router, controls_enabled=True)
    with pytest.raises(ValueError):
        ControlRouter(repository, gateway).execute(router.id, action, parameters)
    gateway.execute.assert_not_called()


def test_guest_control_preserves_configuration_and_confirms_result():
    session = object.__new__(TPLinkLuciSession)
    session._controls_enabled = True
    guest = {
        "guest_2g_enable": "off",
        "guest_5g_enable": "off",
        "guest_2g_ssid": "Visitors",
        "guest_5g_ssid": "Visitors 5G",
        "guest_access": "off",
        "guest_2g_psk_key": "must-not-leak",
    }
    writes = []

    def exchange(path, payload):
        if payload["operation"] == "write":
            writes.append(deepcopy(payload))
            guest.update({key: value for key, value in payload.items() if key != "operation"})
            return {"success": True}
        return {"success": True, "data": deepcopy(guest)}

    session._encrypted = exchange
    assert session.set_guest(True) == {"enabled": True}
    assert writes[0]["guest_2g_ssid"] == "Visitors"
    assert writes[0]["guest_5g_enable"] == "on"
    assert "guest_2g_psk_key" not in writes[0]
    session._controls_enabled = False
    with pytest.raises(RouterProtocolError):
        session.set_guest(False)
    assert len(writes) == 1


def test_ax2_guest_toggle_uses_native_payload_and_confirms_both_bands(monkeypatch, router):
    router = replace(router, controls_enabled=True)
    current = [
        {
            "ID": f"radio-{band}",
            "WifiSsid": "Visitors",
            "ValidTime": 3,
            "SecOpt": "aes",
            "WpaPreSharedKey": "********",
            "EnableFrequency": False,
        }
        for band in ("2g", "5g")
    ]
    writes = []

    def request(path, payload=None):
        if path == "/api/system/encpubkey":
            return {}
        if payload is not None:
            writes.append((path, deepcopy(payload)))
            for item in current:
                changed = payload["data"]["config2g" if item["ID"] == "radio-2g" else "config5g"]
                item["EnableFrequency"] = changed["Enable"]
                item["WifiSsid"] = changed["WifiSsid"]
            return {"errcode": 0}
        return deepcopy(current)

    monkeypatch.setattr(huawei_controls, "_control", lambda _router, operation: operation(request, {"token": "fake"}))
    from bridge.infraestructure.adapters.routers.huawei import settings as huawei_settings

    monkeypatch.setattr(huawei_settings, "encrypt_preserved_key", lambda value, _public: "encrypted:" + value)
    assert huawei_controls.set_guest(router, True)["confirmed"] is True
    assert writes[0][0] == "/api/ntwk/guest_network"
    for band in ("config2g", "config5g"):
        data = writes[0][1]["data"][band]
        assert data["Enable"] is True
        assert data["WpaPreSharedKey"] == "encrypted:********"
        assert data["WifiSsid"] == "Visitors"
    assert huawei_controls.configure_guest(router, {"ssid": "Guests", "password": "secure-pass-123", "enabled": True})[
        "confirmed"
    ]
    for band in ("config2g", "config5g"):
        assert writes[1][1]["data"][band]["WifiSsid"] == "Guests"
        assert writes[1][1]["data"][band]["WpaPreSharedKey"] == "encrypted:secure-pass-123"
    current[0]["WpaPreSharedKey"] = "invalid-masked-key"
    with pytest.raises(RouterCapabilityError):
        huawei_controls.set_guest(router, False)
    assert len(writes) == 2


def test_ax2_guest_action_requires_boolean_and_enabled_controls(router):
    repository, gateway = Mock(), Mock()
    repository.find_by_id.return_value = replace(router, controls_enabled=True)
    assert ControlRouter(repository, gateway).validate("ax2", "set_guest_network", {"enabled": True})[1] == {
        "enabled": True
    }
    with pytest.raises(ValueError):
        ControlRouter(repository, gateway).execute("ax2", "set_guest_network", {"enabled": "on"})
    with pytest.raises(ValueError):
        ControlRouter(repository, gateway).execute("ax2", "configure_guest_network", {"password": "weak"})
    repository.find_by_id.return_value = router
    with pytest.raises(RouterCapabilityError):
        ControlRouter(repository, gateway).execute("ax2", "set_guest_network", {"enabled": True})
    gateway.execute.assert_not_called()


def test_mqtt_rejects_retained_duplicate_and_disabled_commands(router):
    from types import SimpleNamespace

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    repository, gateway, publisher, client = Mock(), Mock(), Mock(), Mock()
    repository.list_all.return_value = (router,)
    repository.find_by_id.return_value = router
    controls = Mock()
    control = ControlRouter(repository, controls)
    subscriber = MqttSubscriber(repository, control, gateway, publisher, client)
    topic = "bridge/" + router.id.encode().hex() + "/command"
    payload = b'{"action":"block_device","parameters":{"mac":"aa:bb:cc:dd:ee:ff"}}'
    for retained, duplicate in ((True, False), (False, True), (False, False)):
        subscriber.on_message(None, None, SimpleNamespace(topic=topic, payload=payload, retain=retained, dup=duplicate))
    subscriber.process_pending()
    controls.execute.assert_not_called()
    gateway.collect.assert_not_called()
    client.publish.assert_called_once()
    assert client.publish.call_args.kwargs == {"retain": False}


def test_mqtt_refresh_reads_without_mutation(router):
    from types import SimpleNamespace

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    repository, control, gateway, publisher, client = Mock(), Mock(), Mock(), Mock(), Mock()
    repository.list_all.return_value = (router,)
    gateway.collect.return_value = (Mock(), ())
    subscriber = MqttSubscriber(repository, control, gateway, publisher, client)
    message = SimpleNamespace(
        topic="bridge/" + router.id.encode().hex() + "/command",
        payload=b'{"action":"refresh"}',
        retain=False,
        dup=False,
    )
    subscriber.on_message(None, None, message)
    subscriber.process_pending()
    gateway.collect.assert_called_once_with(router)
    control.execute.assert_not_called()
    publisher.publish.assert_called_once()


def test_huawei_controls_are_discovered_but_unavailable_by_default(router):
    from bridge.infraestructure.adapters.mqtt.controls import control_configs
    from bridge.infraestructure.adapters.mqtt.publisher import MqttPublisher

    configs = dict(control_configs(router))
    assert len(configs) == 1
    assert all("aabbccddeeff" not in topic for topic in configs)
    client = Mock()
    MqttPublisher(client).publish_discovery(router)
    assert ("bridge/617832/controls_availability", "offline") in [call.args for call in client.publish.call_args_list]


def test_wr849n_control_is_guarded_and_confirms_only_selected_field(router, monkeypatch):
    from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient

    wr = replace(router, brand=RouterBrand.TP_LINK, model="TL-WR849N", controls_enabled=True)
    session, client = Mock(), Mock()
    session.read.side_effect = [
        ({"_stack": "1,0,0,0,0,0", "X_TP_Band": "2.4GHz", "Enable": "1"},),
        ({"_stack": "1,0,0,0,0,0", "X_TP_Band": "2.4GHz", "Enable": "0"},),
    ]
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.write_cgi.return_value = "[error]0\n"
    monkeypatch.setattr(
        "bridge.infraestructure.adapters.routers.router_control_gateway.RouterHttpClient", lambda _: client
    )
    monkeypatch.setattr(
        "bridge.infraestructure.adapters.routers.router_control_gateway.WR849NSession", lambda *_: session
    )
    assert RouterControlGateway().execute(wr, "set_wifi_enabled", {"enabled": False}) == {"confirmed": True}
    client.write_cgi.assert_called_once_with("1,0,0,0,0,0", {"Enable": "0"})
    with RouterHttpClient(router) as http, pytest.raises(RouterProtocolError):
        http.write_cgi("1,0,0,0,0,0", {"Enable": "0"})


def test_cloud_auth_uses_only_login_and_never_exposes_password(monkeypatch):
    import httpx

    from bridge.infraestructure.adapters.routers.tplink import cloud_auth

    seen = []

    def request(self, url, **kwargs):
        seen.append((url, kwargs["json"]))
        return httpx.Response(
            200, json={"error_code": 0, "result": {"token": "synthetic-session"}}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx.Client, "post", request)
    cloud_auth._tokens.clear()
    assert (
        cloud_auth.get_token("test@example.com", "synthetic-password", "https://use1-eweb.tplinkcloud.com")
        == "synthetic-session"
    )
    assert (
        cloud_auth.get_token("test@example.com", "synthetic-password", "https://use1-eweb.tplinkcloud.com")
        == "synthetic-session"
    )
    assert len(seen) == 1
    assert seen[0][0] == "https://use1-eweb.tplinkcloud.com/v2/accounts/login"
    assert set(seen[0][1]) == {"cloudUserName", "cloudPassword"}
    assert "synthetic-password" not in str(cloud_auth._tokens)


def test_command_signature_rejects_tampering_expiry_and_replay():
    import hashlib
    import hmac
    import json
    import time

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    client = Mock()
    client.control_key = b"synthetic-test-key"
    subscriber = MqttSubscriber(Mock(), Mock(), Mock(), Mock(), client)
    command = {
        "action": "block_device",
        "parameters": {"mac": "aa:bb:cc:dd:ee:ff"},
        "timestamp": int(time.time()),
        "nonce": "a" * 32,
    }
    encoded = json.dumps(command, sort_keys=True, separators=(",", ":")).encode()
    command["signature"] = hmac.new(client.control_key, encoded, hashlib.sha256).hexdigest()
    assert subscriber._authorized(command)
    assert not subscriber._authorized(command)
    changed = dict(command, nonce="b" * 32)
    assert not subscriber._authorized(changed)
    assert not subscriber._authorized(dict(command, timestamp=int(time.time()) - 1000))


def test_mqtt_discovery_creates_no_client_devices(router):
    from bridge.infraestructure.adapters.mqtt.controls import control_configs

    configs = dict(control_configs(router))
    assert len(configs) == 1
    assert configs["homeassistant/button/bridge_617832/refresh/config"]["device"]["identifiers"] == ["bridge_617832"]


def test_legacy_client_discovery_is_deleted_once(router):
    import json

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    repository = Mock()
    repository.list_all.return_value = (router,)
    subscriber = MqttSubscriber(repository, Mock(), Mock(), Mock(), Mock())
    payload = {
        "name": "Old notebook · Nome",
        "unique_id": "bridge_617832_aabbccddeeff_name",
        "device": {"identifiers": ["bridge_617832"]},
        "state_topic": "unchanged",
    }
    topic = "homeassistant/text/bridge_617832/aabbccddeeff_name/config"
    assert subscriber._obsolete_client_config(topic, json.dumps(payload))
    assert not subscriber._obsolete_client_config("homeassistant/text/other/name/config", json.dumps(payload))
    subscriber.on_message(None, None, Mock(topic=topic, payload=json.dumps(payload).encode(), retain=True, dup=False))
    subscriber.process_pending()
    subscriber.client.publish.assert_called_once_with(topic, "")


def test_legacy_per_client_state_topics_are_deleted_once():
    from types import SimpleNamespace

    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber

    client = Mock()
    subscriber = MqttSubscriber(Mock(), Mock(), Mock(), Mock(), client)
    topic = "bridge/617832/device/aabbccddeeff"
    message = SimpleNamespace(topic=topic, payload=b"{}", retain=True, dup=False)
    subscriber.on_message(None, None, message)
    subscriber.process_pending()
    client.publish.assert_called_once_with(topic, "")

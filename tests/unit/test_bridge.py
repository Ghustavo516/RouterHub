import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from bridge.application.usecases.poll_routers import PollRouters
from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.execeptions.router_error import RouterConnectionError, RouterProtocolError
from bridge.domain.models.network_metric import NetworkMetric
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.mqtt.discovery import sensor_config
from bridge.infraestructure.adapters.mqtt.publisher import MqttPublisher
from bridge.infraestructure.adapters.persistence.yaml_router_repository import YamlRouterRepository
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.huawei.ax2_adapter import HuaweiAX2Adapter
from bridge.infraestructure.adapters.routers.tplink.archerC60.archer_c60_adapter import ArcherC60Adapter
from bridge.infraestructure.adapters.routers.tplink.archerC60.protocol import TPLinkLuciSession


@pytest.fixture
def router():
    return Router("ax2", "Principal", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "secret")


def test_huawei_normalizes_connected_devices(router, monkeypatch):
    monkeypatch.setattr(
        "bridge.infraestructure.adapters.routers.huawei.ax2_adapter.connect",
        lambda _: {
            "host_info": [
                {"Active": True, "MACAddress": "aa-bb-cc-dd-ee-ff", "IPAddress": "192.168.1.2"},
                {"Active": False, "MACAddress": "00:00:00:00:00:00"},
            ],
            "device": {"UpTime": 300},
            "wan": {
                "IPv4Addr": "203.0.113.1",
                "IPv4Mask": "255.255.255.0",
                "IPv6DnsServers": "2001:db8::53",
                "MTU": 1500,
            },
        },
    )
    metric, devices = HuaweiAX2Adapter().collect(router)
    assert metric.connected_devices_count == 1
    assert metric.uptime_seconds == 300
    assert metric.wan_subnet_mask == "255.255.255.0"
    assert metric.ipv6_dns_servers == "2001:db8::53"
    assert metric.wan_mtu == 1500
    assert devices[0].mac_address == "AA:BB:CC:DD:EE:FF"


def test_tplink_normalization(router, monkeypatch):
    from bridge.infraestructure.adapters.routers.tplink.archerC60 import archer_c60_adapter

    session = Mock()
    session.read_status.return_value = {
        "access_devices_wired": [{"macaddr": "aa:bb:cc:dd:ee:ff", "ipaddr": "192.168.1.2"}],
        "cpu_usage": 0.25,
        "mem_usage": 0.5,
        "wan_macaddr": "AA-BB-CC-DD-EE-FF",
    }
    monkeypatch.setattr(archer_c60_adapter, "TPLinkLuciSession", lambda *_: session)
    metric, devices = ArcherC60Adapter().collect(router)
    assert metric.cpu_usage_percent == 25
    assert metric.memory_usage_percent == 50
    assert metric.wan_mac_address == "AA-BB-CC-DD-EE-FF"
    assert len(devices) == 1
    session.read_status.assert_called_once()


def test_tplink_status_is_only_read():
    session = object.__new__(TPLinkLuciSession)
    session._encrypted = Mock(return_value={"success": True, "data": {"cpu_usage": 0.1}})
    assert session.read_status() == {"cpu_usage": 0.1}
    session._encrypted.assert_called_once_with("/admin/status?form=all", {"operation": "read"})
    assert not hasattr(session, "write")


@pytest.mark.parametrize("path", ["/api/system/reboot", "/api/ntwk/wan", "/api/system/changedevicename"])
def test_huawei_write_endpoints_denied(router, path):
    with RouterHttpClient(router) as client, pytest.raises(RouterProtocolError):
        client.post_json(path, {})


def test_tplink_write_endpoints_denied(router):
    with RouterHttpClient(router) as client, pytest.raises(RouterProtocolError):
        client.post_form("/cgi-bin/luci/;stok=abc/admin/wireless?form=guest", {"operation": "write"})


def test_discovery_and_state_have_no_credentials(router):
    client = Mock()
    metric = NetworkMetric(router.id, RouterStatus.ONLINE, datetime.now(UTC), connected_devices_count=0)
    publisher = MqttPublisher(client)
    publisher.publish_catalog((router,))
    client.reset_mock()
    publisher.publish(router, metric, ())
    publications = dict(call.args for call in client.publish.call_args_list)
    topic, config = sensor_config(router, "connected_devices_count")
    assert topic not in publications
    assert config["availability_mode"] == "all"
    assert config["unique_id"].startswith("bridge_")
    assert "secret" not in json.dumps(publications)
    assert publications["bridge/617832/availability"] == "online"
    assert not any(topic.startswith("homeassistant/") for topic in publications)


def test_uptime_is_displayed_in_hours_and_minutes(router):
    _, config = sensor_config(router, "uptime_seconds")
    assert config["name"] == "Tempo ligado"
    assert "3600" in config["value_template"]
    assert "unit_of_measurement" not in config
    assert "device_class" not in config


def test_discovery_is_published_once_not_on_each_poll(router):
    client = Mock()
    publisher = MqttPublisher(client)
    metric = NetworkMetric(router.id, RouterStatus.ONLINE, datetime.now(UTC))
    publisher.publish_catalog((router,))
    initial = [call.args[0] for call in client.publish.call_args_list if call.args[0].startswith("homeassistant/")]
    assert initial
    client.reset_mock()
    publisher.publish(router, metric, ())
    assert not any(call.args[0].startswith("homeassistant/") for call in client.publish.call_args_list)


def test_poll_failure_does_not_prevent_next_router(router):
    repo, gateway, publisher = Mock(), Mock(), Mock()
    repo.list_all.return_value = (router, router)
    gateway.is_reachable.return_value = True
    metric = NetworkMetric(router.id, RouterStatus.ONLINE, datetime.now(UTC))
    gateway.collect.side_effect = [RouterConnectionError(), (metric, ())]
    assert PollRouters(repo, gateway, publisher).execute() == (False, True)
    publisher.unavailable.assert_called_once_with(router, reachable=True)
    publisher.publish.assert_called_once_with(router, metric, ())


def test_repository_disabled_entry_and_private_error(tmp_path: Path):
    file = tmp_path / "routers.yaml"
    file.write_text("read_only: true\nrouters:\n  - enabled: false\n")
    assert YamlRouterRepository(file).list_all() == ()
    file.write_text('password: "private" invalid')
    with pytest.raises(ValueError) as error:
        YamlRouterRepository(file)
    assert "private" not in str(error.value)


def test_authentication_failure_is_not_retried(router):
    from bridge.domain.execeptions.router_error import RouterAuthenticationError

    repo, gateway, publisher = Mock(), Mock(), Mock()
    repo.list_all.return_value = (router,)
    gateway.is_reachable.return_value = True
    gateway.collect.side_effect = RouterAuthenticationError()
    poll = PollRouters(repo, gateway, publisher)
    assert poll.execute() == (False,)
    assert poll.execute() == (False,)
    gateway.collect.assert_called_once()
    publisher.unavailable.assert_called_with(router, reachable=True)


def test_authentication_retries_after_router_disconnects_and_returns(router):
    from bridge.domain.execeptions.router_error import RouterAuthenticationError

    repo, gateway, publisher = Mock(), Mock(), Mock()
    repo.list_all.return_value = (router,)
    gateway.is_reachable.side_effect = (True, True, False, True)
    metric = NetworkMetric(router.id, RouterStatus.ONLINE, datetime.now(UTC))
    gateway.collect.side_effect = [RouterAuthenticationError(), (metric, ())]
    poll = PollRouters(repo, gateway, publisher)

    assert poll.execute() == (False,)
    assert poll.execute() == (False,)
    assert poll.execute() == (False,)
    assert poll.execute() == (True,)
    assert gateway.collect.call_count == 2
    assert [call.kwargs["reachable"] for call in publisher.unavailable.call_args_list] == [True, True, False]


def test_huawei_authentication_and_read_only_flow(monkeypatch):
    import hashlib

    from bridge.infraestructure.adapters.routers.huawei.protocol import _connect, _signature

    client = Mock()
    client.get_text.return_value = (
        '<meta name="csrf_param" content="p"><meta name="csrf_token" content="t">g_userScram = 1'
    )
    monkeypatch.setattr("bridge.infraestructure.adapters.routers.huawei.protocol.secrets.token_hex", lambda _: "nonce")
    salted = hashlib.pbkdf2_hmac("sha256", b"test", b"salt", 1)
    server_key = _signature(salted, "Server Key")
    client.post_json.side_effect = [
        {"err": 0, "salt": b"salt".hex(), "iterations": 1, "servernonce": "nonce-server"},
        {
            "err": 0,
            "rsan": "abcd",
            "serversignature": _signature(server_key, "nonce,nonce-server,nonce-server").hex(),
            "rsapubkeysignature": _signature(bytes.fromhex("abcd"), server_key).hex(),
        },
    ]
    client.get_json.return_value = []
    assert _connect(client, "admin", "test")["authenticated"] is True
    # Vector independently generated by the JavaScript served by the AX2, using synthetic credentials.
    assert client.post_json.call_args_list[1].args[1]["data"]["clientproof"] == (
        "5088cde612101f78cb92fc42524b1dde4c8cac5160b4aa0d26229a9584ca4993"
    )
    assert [call.args[0] for call in client.post_json.call_args_list] == [
        "/api/system/user_login_nonce",
        "/api/system/user_login_proof",
    ]
    assert all(call.args[0].startswith("/api/") for call in client.get_json.call_args_list)


def test_tplink_forbids_encrypted_write_before_network():
    session = object.__new__(TPLinkLuciSession)
    with pytest.raises(RouterProtocolError):
        session._encrypted("/admin/status?form=all", {"operation": "write"})


def test_wr849n_parser_handles_empty_lists_and_embedded_equals():
    from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_protocol import parse_response

    assert parse_response("[error]0\n") == ()
    assert parse_response("[1,0,0,0,0,0]0\nhostName=a=b\n[error]0\n") == ({"hostName": "a=b"},)
    for payload in ("[error]710\n", "<html>login</html>", "[0,0,0,0,0,0]0\nupTime=5\n"):
        with pytest.raises(RouterProtocolError):
            parse_response(payload)


def test_wr849n_cgi_rejects_writes(router):
    with RouterHttpClient(router) as client:
        for operation in (2, 3, 4, 7, 8):
            with pytest.raises(RouterProtocolError):
                client.read_cgi(operation, "[IGD_DEV_INFO#0#0]0,0\r\n")
        with pytest.raises(RouterProtocolError):
            client.read_cgi(1, "[UNKNOWN#0#0]0,0\r\n")


def test_wr849n_routes_and_normalizes_leases(router, monkeypatch):
    from dataclasses import replace

    from bridge.infraestructure.adapters.routers.router_gateway import RouterGateway

    session = Mock()
    session.read.side_effect = [
        ({"upTime": "12", "softwareVersion": "1.0", "hardwareVersion": "v6"},),
        ({"MACAddress": "aa:bb:cc:dd:ee:ff", "hostName": "phone", "IPAddress": "192.168.3.8"},),
        ({"connectionStatus": "Disconnected", "externalIPAddress": "0.0.0.0"},),
        ({"SSID": "Test WiFi", "status": "Up"},),
    ]
    monkeypatch.setattr(
        "bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_adapter.WR849NSession", lambda *_: session
    )
    metric, devices = RouterGateway().collect(replace(router, brand=RouterBrand.TP_LINK, model="TL-WR849N"))
    assert metric.uptime_seconds == 12
    assert metric.connected_devices_count is None
    assert metric.dhcp_leases_count == 1
    assert metric.wan_ip_address is None
    assert metric.wifi_networks == ("Test WiFi",)
    assert devices[0].connection_type == "dhcp_lease"
    assert [call.args[0] for call in session.read.call_args_list] == [
        "IGD_DEV_INFO",
        "LAN_HOST_ENTRY",
        "WAN_IP_CONN",
        "LAN_WLAN",
    ]

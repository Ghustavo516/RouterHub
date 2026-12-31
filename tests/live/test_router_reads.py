"""Opt-in checks against the configured devices: authentication and reads only."""

import os
from pathlib import Path

import pytest

from bridge.domain.enums.router_status import RouterStatus
from bridge.domain.execeptions.router_error import RouterError
from bridge.infraestructure.adapters.persistence.yaml_router_repository import YamlRouterRepository
from bridge.infraestructure.adapters.routers.router_gateway import RouterGateway

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("BRIDGE_LIVE_TESTS") != "1", reason="Validação de aparelhos reais é opt-in."),
]


@pytest.mark.parametrize("model", ["AX2", "Archer C60", "TL-WR849N"])
def test_real_router_reads(model):
    repository = YamlRouterRepository(Path(os.environ.get("BRIDGE_ROUTERS_FILE", "config/routers.local.yaml")))
    router = next((router for router in repository.list_all() if router.model == model), None)
    assert router is not None, "O aparelho precisa estar cadastrado e habilitado."
    gateway = RouterGateway()
    try:
        first, devices = gateway.collect(router)
        second, _ = gateway.collect(router)
    except RouterError as error:
        pytest.fail(f"{model}: {error}", pytrace=False)
    assert first.status == second.status == RouterStatus.ONLINE
    assert second.observed_at >= first.observed_at
    if first.uptime_seconds is not None:
        assert second.uptime_seconds >= first.uptime_seconds
    assert len({device.mac_address for device in devices}) == len(devices)
    if model == "TL-WR849N":
        assert first.dhcp_leases_count == len(devices)
        assert first.connected_devices_count is None
        assert first.firmware_version
        assert first.hardware_version
        assert first.wifi_networks is not None

"""Protocol-based driver registry; manufacturer recognition never implies universal compatibility."""

from dataclasses import dataclass

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterCapabilityError
from bridge.infraestructure.adapters.routers.huawei.ax2_adapter import HuaweiAX2Adapter
from bridge.infraestructure.adapters.routers.standard.adapters import MikroTikRestAdapter, OpenWrtUbusAdapter
from bridge.infraestructure.adapters.routers.tplink.archerC60.archer_c60_adapter import ArcherC60Adapter
from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_adapter import WR849NAdapter


@dataclass(frozen=True)
class Driver:
    identifier: str
    factory: type
    validation: str


DRIVERS = {
    "huawei_ax2": Driver("huawei_ax2", HuaweiAX2Adapter, "physical_read_only"),
    "tplink_luci": Driver("tplink_luci", ArcherC60Adapter, "authentication_pending"),
    "tplink_wr849n": Driver("tplink_wr849n", WR849NAdapter, "physical_read_only"),
    "mikrotik_rest": Driver("mikrotik_rest", MikroTikRestAdapter, "mock_only"),
    "openwrt_ubus": Driver("openwrt_ubus", OpenWrtUbusAdapter, "mock_only"),
}


def resolve_driver(router):
    protocol = router.protocol
    model = router.model.lower().replace(" ", "").replace("-", "")
    if protocol == "auto":
        if router.brand == RouterBrand.HUAWEI and model == "ax2":
            protocol = "huawei_ax2"
        elif router.brand == RouterBrand.TP_LINK and model in {"c60", "archerc60"}:
            protocol = "tplink_luci"
        elif router.brand == RouterBrand.TP_LINK and model == "tlwr849n":
            protocol = "tplink_wr849n"
        elif router.brand == RouterBrand.MIKROTIK:
            protocol = "mikrotik_rest"
        elif router.brand == RouterBrand.OPENWRT:
            protocol = "openwrt_ubus"
    if protocol not in DRIVERS:
        raise RouterCapabilityError("Não há conector validado para este modelo/protocolo.")
    return DRIVERS[protocol]

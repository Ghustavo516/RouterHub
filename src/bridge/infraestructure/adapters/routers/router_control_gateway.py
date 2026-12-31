from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.execeptions.router_error import RouterCapabilityError
from bridge.infraestructure.adapters.routers.http_client import RouterHttpClient
from bridge.infraestructure.adapters.routers.huawei import controls
from bridge.infraestructure.adapters.routers.huawei import settings as huawei_settings
from bridge.infraestructure.adapters.routers.tplink.archerC60.protocol import TPLinkLuciSession
from bridge.infraestructure.adapters.routers.tplink.archerC60.settings import C60Settings
from bridge.infraestructure.adapters.routers.tplink.wr849n.settings import WR849NSettings
from bridge.infraestructure.adapters.routers.tplink.wr849n.wr849n_protocol import WR849NSession, parse_response


class RouterControlGateway:
    def execute(self, router, action, parameters):
        if not router.controls_enabled:
            raise RouterCapabilityError("Controles desativados neste roteador.")
        model = router.model.lower().replace(" ", "").replace("-", "")
        if router.brand == RouterBrand.HUAWEI and model == "ax2":
            if action == "reboot":
                return controls.reboot(router)
            if action == "set_guest_network":
                return controls.set_guest(router, parameters["enabled"])
            if action == "configure_guest_network":
                return controls.configure_guest(router, parameters)
            if action == "configure_wifi":
                return huawei_settings.configure(router, parameters)
            if action == "rename_wifi_network":
                return huawei_settings.configure(
                    router, {"band": "2g", "settings": {"ssid": parameters["ssid"]}}, both=True
                )
            mac = parameters.get("mac")
            if action in {"block_device", "unblock_device"}:
                return controls.set_blocked(router, mac, action == "block_device")
            if action == "rename_device":
                return controls.rename_device(router, mac, parameters["name"])
            if action == "limit_bandwidth":
                return controls.set_bandwidth(router, mac, parameters["upload_kbps"], parameters["download_kbps"])
            reservation = {
                "reserve_ip_address": "create",
                "update_ip_reservation": "update",
                "remove_ip_reservation": "delete",
            }
            if action in reservation:
                return controls.change_reservation(router, mac, parameters.get("ip"), reservation[action])
        elif router.brand == RouterBrand.TP_LINK and model in {"c60", "archerc60"}:
            with RouterHttpClient(router) as client:
                session = TPLinkLuciSession(client, router)
                if action == "set_guest_network":
                    return session.set_guest(parameters["enabled"])
                if action in {"configure_wifi", "configure_dhcp"}:
                    return C60Settings(session).configure(action, parameters)
                if action == "reboot":
                    return session.reboot()
        elif (
            router.brand == RouterBrand.TP_LINK
            and model == "tlwr849n"
            and action in {"set_wifi_enabled", "rename_wifi_network", "configure_wifi", "reboot"}
        ):
            with RouterHttpClient(router) as client:
                session = WR849NSession(client, router)
                if action == "reboot":
                    parse_response(client.reboot_cgi())
                    return {"accepted": True, "message": "Reinicialização solicitada ao WR849N; aguarde seu retorno."}
                if action == "configure_wifi":
                    return WR849NSettings(session, client).configure(parameters)
                radios = session.read("LAN_WLAN", include_stack=True)
                radio = next((entry for entry in radios if entry.get("X_TP_Band") in {"2.4GHz", "2.4G"}), radios[0])
                attributes = (
                    {"Enable": "1" if parameters["enabled"] else "0"}
                    if action == "set_wifi_enabled"
                    else {"SSID": parameters["ssid"]}
                )
                parse_response(client.write_cgi(radio["_stack"], attributes))
                confirmed = session.read("LAN_WLAN", include_stack=True)
                match = next((entry for entry in confirmed if entry["_stack"] == radio["_stack"]), {})
                if any(match.get(key, match.get(key.lower())) != value for key, value in attributes.items()):
                    raise RouterCapabilityError("A alteração Wi-Fi não foi confirmada pelo roteador.")
                return {"confirmed": True}
        raise RouterCapabilityError("Este controle não é suportado neste modelo/firmware.")

    def read_settings(self, router):
        model = router.model.lower().replace(" ", "").replace("-", "")
        if router.brand == RouterBrand.HUAWEI and model == "ax2":
            return huawei_settings.snapshot(router)
        if router.brand == RouterBrand.TP_LINK and model == "tlwr849n":
            with RouterHttpClient(router) as client:
                return WR849NSettings(WR849NSession(client, router), client).snapshot()
        if router.brand != RouterBrand.TP_LINK or model not in {"c60", "archerc60"}:
            raise RouterCapabilityError("Configurações detalhadas indisponíveis neste conector.")
        with RouterHttpClient(router) as client:
            return C60Settings(TPLinkLuciSession(client, router)).snapshot()

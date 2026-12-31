"""Administrator-only Bridge panel with password reauthentication and signed MQTT commands."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path

from aiohttp import web
from homeassistant.components import mqtt, panel_custom, persistent_notification
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.core import callback

DOMAIN = "bridge_admin"
ACTIONS = {
    "reboot_all",
    "read_settings",
    "configure_wifi",
    "configure_dhcp",
    "reboot",
    "diagnostics",
    "create_schedule",
    "cancel_schedule",
    "approve_device",
    "refresh",
    "block_device",
    "unblock_device",
    "rename_device",
    "limit_bandwidth",
    "reserve_ip_address",
    "update_ip_reservation",
    "remove_ip_reservation",
    "set_guest_network",
    "configure_guest_network",
    "set_wifi_enabled",
    "rename_wifi_network",
}


def signing_key(password):
    return hashlib.sha256(("bridge-control-v1\0" + password).encode()).digest()


async def async_setup(hass, config):
    if DOMAIN in hass.data:
        return True
    hass.data[DOMAIN] = {"sessions": {}, "failures": {}}
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig("/bridge_admin/panel.js", str(Path(__file__).parent / "www" / "bridge-panel.js"), False),
        ]
    )
    hass.http.register_view(UnlockView(hass))
    hass.http.register_view(ActionView(hass))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="bridge",
        webcomponent_name="bridge-admin-panel",
        sidebar_title="Bridge",
        sidebar_icon="mdi:router-network",
        module_url="/bridge_admin/panel.js",
        require_admin=True,
    )

    @callback
    def receive_event(message):
        process_event(hass, message)

    await mqtt.async_subscribe(hass, "bridge/+/events", receive_event, qos=1)
    return True


async def async_setup_entry(hass, entry):
    return await async_setup(hass, {})


@callback
def process_event(hass, message):
    if getattr(message, "retain", False) or len(message.payload) > 8192:
        return
    match = re.fullmatch(r"bridge/([a-f0-9]{2,256})/events", message.topic)
    if not match:
        return
    try:
        event = json.loads(message.payload)
        if not isinstance(event, dict) or type(event.get("id")) is not int:
            return
    except (ValueError, TypeError):
        return
    node = match[1]
    last_ids = hass.data[DOMAIN].setdefault("last_event_ids", {})
    if event["id"] <= last_ids.get(node, 0):
        return
    last_ids[node] = event["id"]
    hass.bus.async_fire("bridge_network_event", {"node": node, **event})
    notification = f"bridge_router_{node}"
    if event.get("kind") == "router_offline":
        persistent_notification.async_create(
            hass, "Um roteador parou de responder. Consulte o painel Bridge.", "Bridge: roteador offline", notification
        )
    elif event.get("kind") == "router_online":
        persistent_notification.async_dismiss(hass, notification)
    elif event.get("kind") in {"new_client", "client_approved"}:
        mac = event.get("mac", "")
        if not isinstance(mac, str) or not re.fullmatch(r"(?:[A-F0-9]{2}:){5}[A-F0-9]{2}", mac):
            return
        identifier = f"bridge_client_{node}_{mac.replace(':', '')}"
        if event["kind"] == "client_approved":
            persistent_notification.async_dismiss(hass, identifier)
        else:
            persistent_notification.async_create(
                hass,
                f"Cliente {mac} observado pela primeira vez. Revise em Bridge → Histórico e aprovações.",
                "Bridge: novo dispositivo",
                identifier,
            )


class UnlockView(HomeAssistantView):
    url = "/api/bridge_admin/unlock"
    name = "api:bridge_admin:unlock"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    async def post(self, request):
        user = request["hass_user"]
        if not user.is_admin:
            raise web.HTTPForbidden()
        state = self.hass.data[DOMAIN]
        now = time.monotonic()
        failures = state["failures"].get(user.id, [])
        failures = [timestamp for timestamp in failures if now - timestamp < 60]
        state["failures"][user.id] = failures
        if len(failures) >= 3:
            return web.json_response({"error": "Aguarde um minuto antes de tentar novamente."}, status=429)
        try:
            payload = await request.json()
            password = payload.get("password")
            if not isinstance(password, str) or not password or len(password) > 1024:
                raise ValueError()
            credential = next(c for c in user.credentials if c.auth_provider_type == "homeassistant")
            provider = self.hass.auth.get_auth_provider("homeassistant", credential.auth_provider_id)
            await provider.async_validate_login(credential.data["username"], password)
        except Exception:
            failures.append(now)
            return web.json_response({"error": "Senha inválida ou conta local indisponível."}, status=403)
        token = secrets.token_urlsafe(32)
        state["sessions"][user.id] = (now + 600, token)
        state["failures"].pop(user.id, None)
        return web.json_response({"session": token, "expires_in": 600})


class ActionView(HomeAssistantView):
    url = "/api/bridge_admin/action"
    name = "api:bridge_admin:action"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    async def post(self, request):
        user = request["hass_user"]
        session = self.hass.data[DOMAIN]["sessions"].get(user.id)
        supplied = request.headers.get("X-Bridge-Session", "")
        if (
            not user.is_admin
            or not session
            or session[0] < time.monotonic()
            or not secrets.compare_digest(session[1], supplied)
        ):
            raise web.HTTPForbidden()
        try:
            data = await request.json()
            node = data["node"]
            if (
                not isinstance(node, str)
                or not 2 <= len(node) <= 256
                or bytes.fromhex(node).decode().encode().hex() != node
            ):
                raise ValueError()
            if data.get("action") not in ACTIONS or not isinstance(data.get("parameters", {}), dict):
                raise ValueError()
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise web.HTTPBadRequest() from None
        entries = self.hass.config_entries.async_entries("mqtt")
        if not entries:
            return web.json_response({"error": "MQTT não está configurado."}, status=503)
        password = (entries[0].data | entries[0].options).get("password")
        if not isinstance(password, str) or not password:
            return web.json_response({"error": "A autenticação MQTT administrativa está indisponível."}, status=503)
        nonce = secrets.token_hex(16)
        command = {
            "action": data["action"],
            "parameters": data.get("parameters", {}),
            "timestamp": int(time.time()),
            "nonce": nonce,
        }
        encoded = json.dumps(command, sort_keys=True, separators=(",", ":"))
        command["signature"] = hmac.new(signing_key(password), encoded.encode(), hashlib.sha256).hexdigest()
        future = asyncio.get_running_loop().create_future()

        def response(message):
            try:
                result = json.loads(message.payload)
                if result.get("request_id") == nonce and not future.done():
                    future.set_result(result)
            except (ValueError, TypeError):
                return

        unsubscribe = await mqtt.async_subscribe(self.hass, f"bridge/{node}/result", response, qos=1)
        try:
            await mqtt.async_publish(self.hass, f"bridge/{node}/command", json.dumps(command), qos=1, retain=False)
            result = await asyncio.wait_for(future, timeout=25)
            return web.json_response(result, status=200 if result.get("success") else 409)
        except TimeoutError:
            return web.json_response({"error": "O Bridge não confirmou a ação no prazo."}, status=504)
        finally:
            unsubscribe()

"""Native Home Assistant services for signed Bridge MQTT commands and network events."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time

from homeassistant.components import mqtt, persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry

DOMAIN = "bridge_admin"
ACTIONS = {"set_guest_network", "block_device", "unblock_device", "refresh", "reboot"}
MAC_PATTERN = re.compile(r"(?:[A-Fa-f0-9]{2}:){5}[A-Fa-f0-9]{2}")


def signing_key(password):
    return hashlib.sha256(("bridge-control-v1\0" + password).encode()).digest()


async def async_setup(hass, config):
    if DOMAIN in hass.data:
        return True
    hass.data[DOMAIN] = {"last_event_ids": {}}

    @callback
    def cleanup_legacy_entities(_event):
        registry = entity_registry.async_get(hass)
        for entity in tuple(registry.entities.values()):
            if (
                entity.platform == "mqtt"
                and entity.entity_id.startswith(("switch.", "text."))
                and re.fullmatch(r"bridge_[a-f0-9]+_(guest|wifi|wifi_enabled|ssid)", entity.unique_id)
            ):
                registry.async_remove(entity.entity_id)

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, cleanup_legacy_entities)

    async def command_service(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("Somente administradores podem controlar os roteadores.")

        node = call.data.get("node")
        action = call.data.get("action")
        if not isinstance(node, str) or not re.fullmatch(r"[a-f0-9]{2,256}", node) or action not in ACTIONS:
            raise HomeAssistantError("Roteador ou ação inválida.")

        parameters = call.data.get("parameters") or {}
        if not isinstance(parameters, dict):
            raise HomeAssistantError("Parâmetros inválidos.")
        if action in {"block_device", "unblock_device"}:
            selected = call.data.get("mac_entity")
            state = hass.states.get(selected) if isinstance(selected, str) else None
            if state is None or not MAC_PATTERN.fullmatch(state.state):
                raise HomeAssistantError("Informe um MAC válido no campo do cliente.")
            parameters = {"mac": state.state}
        if action == "set_guest_network" and (
            set(parameters) != {"enabled"} or type(parameters["enabled"]) is not bool
        ):
            raise HomeAssistantError("O estado da rede de convidados deve ser booleano.")
        if action == "reboot" and parameters != {"confirmation": "REINICIAR"}:
            raise HomeAssistantError("Confirmação de reinício inválida.")
        result = await send_command(hass, node, action, parameters)
        if not result.get("success"):
            raise HomeAssistantError(result.get("error", "O roteador não confirmou a operação."))

    hass.services.async_register(DOMAIN, "command", command_service)

    @callback
    def receive_event(message):
        process_event(hass, message)

    await mqtt.async_subscribe(hass, "bridge/+/events", receive_event, qos=1)
    return True


async def async_setup_entry(hass, entry):
    return await async_setup(hass, {})


async def send_command(hass, node, action, parameters):
    entries = hass.config_entries.async_entries("mqtt")
    if not entries:
        raise HomeAssistantError("MQTT não está configurado.")
    password = (entries[0].data | entries[0].options).get("password")
    if not isinstance(password, str) or not password:
        raise HomeAssistantError("A autenticação MQTT administrativa está indisponível.")

    nonce = secrets.token_hex(16)
    command = {"action": action, "parameters": parameters, "timestamp": int(time.time()), "nonce": nonce}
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

    unsubscribe = await mqtt.async_subscribe(hass, f"bridge/{node}/result", response, qos=1)
    try:
        await mqtt.async_publish(hass, f"bridge/{node}/command", json.dumps(command), qos=1, retain=False)
        return await asyncio.wait_for(future, timeout=25)
    except TimeoutError as error:
        raise HomeAssistantError("O Bridge não confirmou a ação no prazo.") from error
    finally:
        unsubscribe()


@callback
def process_event(hass, message):
    if getattr(message, "retain", False) or len(message.payload) > 8192:
        return
    match = re.fullmatch(r"bridge/([a-f0-9]{2,256})/events", message.topic)
    if match is None:
        return
    try:
        event = json.loads(message.payload)
        if not isinstance(event, dict) or type(event.get("id")) is not int:
            return
    except (ValueError, TypeError):
        return

    node = match[1]
    last_ids = hass.data[DOMAIN]["last_event_ids"]
    if event["id"] <= last_ids.get(node, 0):
        return
    last_ids[node] = event["id"]
    hass.bus.async_fire("bridge_network_event", {"node": node, **event})
    identifier = f"bridge_router_{node}"
    if event.get("kind") == "router_offline":
        persistent_notification.async_create(hass, "Um roteador parou de responder.", "Bridge", identifier)
    elif event.get("kind") == "router_online":
        persistent_notification.async_dismiss(hass, identifier)

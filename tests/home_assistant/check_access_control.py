"""Smoke tests against the Home Assistant Python runtime."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

component_root = (
    Path("/config")
    if Path("/config/custom_components").exists()
    else Path(__file__).resolve().parents[2] / "home_assistant"
)
sys.path.insert(0, str(component_root))
from custom_components.bridge_admin import async_setup, process_event, send_command, signing_key  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402


class NativeBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.services = {}
        self.listeners = {}
        self.hass = SimpleNamespace(
            data={},
            auth=SimpleNamespace(async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True))),
            services=SimpleNamespace(
                async_register=lambda domain, name, handler: self.services.setdefault(name, handler)
            ),
            states=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state="AA:BB:CC:DD:EE:FF"))),
            bus=SimpleNamespace(
                async_fire=Mock(), async_listen_once=lambda event, handler: self.listeners.setdefault(event, handler)
            ),
            config_entries=SimpleNamespace(
                async_entries=Mock(return_value=[SimpleNamespace(data={"password": "test-mqtt-secret"}, options={})])
            ),
        )
        with (
            patch("custom_components.bridge_admin.mqtt.async_subscribe", new_callable=AsyncMock),
            patch("custom_components.bridge_admin.entity_registry.async_get") as get_registry,
        ):
            get_registry.return_value.entities = {}
            await async_setup(self.hass, {})

    async def test_obsolete_bridge_controls_are_removed_from_registry(self):
        legacy = SimpleNamespace(platform="mqtt", entity_id="switch.router_guest", unique_id="bridge_616263_guest")
        current = SimpleNamespace(platform="mqtt", entity_id="sensor.router_ssid", unique_id="bridge_616263_ssid")
        self.hass.data.clear()
        with (
            patch("custom_components.bridge_admin.mqtt.async_subscribe", new_callable=AsyncMock),
            patch("custom_components.bridge_admin.entity_registry.async_get") as get_registry,
        ):
            get_registry.return_value.entities = {"legacy": legacy, "current": current}
            await async_setup(self.hass, {})
            next(iter(self.listeners.values()))(None)
        get_registry.return_value.async_remove.assert_called_once_with("switch.router_guest")

    async def test_admin_service_signs_guest_command(self):
        call = SimpleNamespace(
            context=SimpleNamespace(user_id="admin"),
            data={"node": "617832", "action": "set_guest_network", "parameters": {"enabled": True}},
        )
        with patch("custom_components.bridge_admin.send_command", new_callable=AsyncMock) as send:
            send.return_value = {"success": True}
            await self.services["command"](call)
        send.assert_awaited_once_with(self.hass, "617832", "set_guest_network", {"enabled": True})

    async def test_non_admin_cannot_control(self):
        self.hass.auth.async_get_user.return_value = SimpleNamespace(is_admin=False)
        call = SimpleNamespace(
            context=SimpleNamespace(user_id="ordinary"), data={"node": "617832", "action": "refresh"}
        )
        with self.assertRaises(HomeAssistantError):
            await self.services["command"](call)

    async def test_selected_mac_and_invalid_mac(self):
        call = SimpleNamespace(
            context=SimpleNamespace(user_id="admin"),
            data={"node": "617832", "action": "block_device", "mac_entity": "input_text.bridge_client_mac"},
        )
        with patch("custom_components.bridge_admin.send_command", new_callable=AsyncMock) as send:
            send.return_value = {"success": True}
            await self.services["command"](call)
        send.assert_awaited_once_with(self.hass, "617832", "block_device", {"mac": "AA:BB:CC:DD:EE:FF"})
        self.hass.states.get.return_value = SimpleNamespace(state="invalid")
        with self.assertRaises(HomeAssistantError):
            await self.services["command"](call)

    async def test_mqtt_command_has_fresh_signature_and_no_password(self):
        published = []
        callbacks = {}

        async def subscribe(hass, topic, callback, qos):
            callbacks[topic] = callback
            return Mock()

        async def publish(hass, topic, payload, qos, retain):
            published.append((topic, json.loads(payload)))
            response = {"request_id": published[-1][1]["nonce"], "success": True}
            callbacks["bridge/617832/result"](SimpleNamespace(payload=json.dumps(response)))

        with (
            patch("custom_components.bridge_admin.mqtt.async_subscribe", subscribe),
            patch("custom_components.bridge_admin.mqtt.async_publish", publish),
        ):
            result = await send_command(self.hass, "617832", "refresh", {})
        self.assertTrue(result["success"])
        topic, command = published[0]
        self.assertEqual(topic, "bridge/617832/command")
        self.assertNotIn("test-mqtt-secret", json.dumps(command))
        self.assertEqual(len(command["signature"]), 64)
        self.assertEqual(len(signing_key("test-mqtt-secret")), 32)

    async def test_events_ignore_retained_and_duplicates(self):
        event = {"id": 3, "kind": "router_offline"}
        message = SimpleNamespace(topic="bridge/617832/events", payload=json.dumps(event), retain=False)
        with patch("custom_components.bridge_admin.persistent_notification.async_create") as notify:
            process_event(self.hass, message)
            process_event(self.hass, message)
        self.hass.bus.async_fire.assert_called_once()
        notify.assert_called_once()
        message.retain = True
        process_event(self.hass, message)
        self.hass.bus.async_fire.assert_called_once()


if __name__ == "__main__":
    unittest.main()

"""Run inside the official Home Assistant container; uses synthetic users and no router traffic."""

import json
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

sys.path.insert(0, "/config")
from custom_components.bridge_admin import ActionView, UnlockView  # noqa: E402


class Request:
    def __init__(self, user, payload, token=""):
        self.user, self.payload = user, payload
        self.headers = {"X-Bridge-Session": token}

    def __getitem__(self, key):
        return self.user

    async def json(self):
        return self.payload


class AccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = SimpleNamespace(
            id="admin",
            is_admin=True,
            credentials=[
                SimpleNamespace(
                    auth_provider_type="homeassistant",
                    auth_provider_id=None,
                    data={"username": "synthetic-admin"},
                )
            ],
        )
        self.provider = SimpleNamespace(async_validate_login=AsyncMock())
        self.hass = SimpleNamespace(
            data={"bridge_admin": {"sessions": {}, "failures": {}}},
            auth=SimpleNamespace(get_auth_provider=Mock(return_value=self.provider)),
            config_entries=SimpleNamespace(
                async_entries=Mock(
                    return_value=[
                        SimpleNamespace(
                            data={"password": "synthetic-mqtt-password"},
                            options={},
                        )
                    ]
                )
            ),
        )

    async def test_unlock_requires_password_and_locks_out_repeated_failures(self):
        view = UnlockView(self.hass)
        self.provider.async_validate_login.side_effect = ValueError()
        for _ in range(3):
            response = await view.post(Request(self.user, {"password": "wrong"}))
            self.assertEqual(response.status, 403)
        response = await view.post(Request(self.user, {"password": "wrong"}))
        self.assertEqual(response.status, 429)
        self.assertEqual(self.provider.async_validate_login.await_count, 3)
        self.assertFalse(self.hass.data["bridge_admin"]["sessions"])

    async def test_non_admin_cannot_unlock(self):
        self.user.is_admin = False
        with self.assertRaises(web.HTTPForbidden):
            await UnlockView(self.hass).post(Request(self.user, {"password": "anything"}))
        self.provider.async_validate_login.assert_not_awaited()

    async def test_unlock_and_signed_action_round_trip(self):
        response = await UnlockView(self.hass).post(Request(self.user, {"password": "synthetic-password"}))
        token = json.loads(response.body)["session"]
        self.assertGreater(self.hass.data["bridge_admin"]["sessions"]["admin"][0], time.monotonic())
        callbacks = []
        messages = []

        async def subscribe(hass, topic, callback, **kwargs):
            callbacks.append(callback)
            return Mock()

        async def publish(hass, topic, payload, **kwargs):
            command = json.loads(payload)
            messages.append(command)
            callbacks[0](SimpleNamespace(payload=json.dumps({"success": True, "request_id": command["nonce"]})))

        with (
            patch("custom_components.bridge_admin.mqtt.async_subscribe", subscribe),
            patch("custom_components.bridge_admin.mqtt.async_publish", publish),
        ):
            response = await ActionView(self.hass).post(
                Request(
                    self.user,
                    {"node": "74657374", "action": "refresh", "parameters": {}},
                    token,
                )
            )
        self.assertEqual(response.status, 200)
        self.assertTrue(json.loads(response.body)["success"])
        self.assertIn("signature", messages[0])
        self.assertNotIn("synthetic-password", json.dumps(messages))
        self.assertNotIn("synthetic-mqtt-password", json.dumps(messages))

    async def test_missing_expired_and_wrong_sessions_are_denied(self):
        view = ActionView(self.hass)
        for session, token in (
            (None, ""),
            ((time.monotonic() - 1, "token"), "token"),
            ((time.monotonic() + 100, "token"), "wrong"),
        ):
            if session:
                self.hass.data["bridge_admin"]["sessions"][self.user.id] = session
            with self.assertRaises(web.HTTPForbidden):
                await view.post(Request(self.user, {}, token))


if __name__ == "__main__":
    unittest.main()

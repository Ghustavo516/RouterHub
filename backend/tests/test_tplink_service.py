"""Test TP-Link mapping and guest control without touching the access point."""

from unittest import TestCase
from unittest.mock import patch

from app.services import tplink_luci


class FakeSession:
    mode = "ap"

    def __init__(self, *_args):
        self.guest = {"guest_access": "on", "guest_isolate": "off", "guest_2g_enable": "off",
                      "guest_2g_ssid": "Visitors", "guest_2g_hidden": "off", "guest_5g_enable": "off",
                      "guest_5g_ssid": "Visitors 5G", "guest_5g_hidden": "off", "guest_2g_psk_key": "private"}
        self.writes = []

    def read(self, path, **_params):
        if path.endswith("form=all"):
            return {"success": True, "data": {"cpu_usage": 0.57, "mem_usage": 0.42,
                "wireless_2g_enable": "on", "wireless_2g_ssid": "Home",
                "wireless_5g_enable": "on", "wireless_5g_ssid": "Home 5G",
                "access_devices_wired": [{"macaddr": "AA:BB:CC:DD:EE:FF", "hostname": "TV", "ipaddr": "192.168.3.8"}],
                "access_devices_wireless_host": [{"macaddr": "11:22:33:44:55:66", "hostname": "Phone", "ipaddr": "192.168.3.9"}],
                "guest_2g_enable": self.guest["guest_2g_enable"], "guest_5g_enable": self.guest["guest_5g_enable"],
                "wan_ipv4_ipaddr": "0.0.0.0", "wireless_2g_psk_key": "must-not-leak"}}
        return {"success": True, "data": dict(self.guest)}

    def write(self, path, **params):
        self.writes.append((path, params))
        self.guest.update(params)
        return {"success": True}


class TPLinkServiceTests(TestCase):
    def setUp(self):
        self.session = FakeSession()
        self.patcher = patch.object(tplink_luci, "TPLinkLuciSession", return_value=self.session)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_maps_ap_telemetry_without_exposing_wifi_secrets(self):
        result = tplink_luci.read_telemetry("router", "admin", "secret")
        self.assertEqual(result["clients"], 2)
        self.assertEqual((result["cpu"], result["memory"]), (57, 42))
        self.assertEqual(result["wanIp"], "—")
        self.assertEqual(result["wifiNetworks"], ["Home", "Home 5G"])
        self.assertNotIn("must-not-leak", str(result))

    def test_guest_toggle_preserves_existing_settings(self):
        result = tplink_luci.set_guest("router", "admin", "secret", True)
        self.assertEqual(result, {"enabled": True})
        payload = self.session.writes[0][1]
        self.assertEqual(payload["guest_2g_ssid"], "Visitors")
        self.assertEqual(payload["guest_5g_ssid"], "Visitors 5G")
        self.assertEqual(payload["guest_2g_enable"], "on")
        self.assertNotIn("guest_2g_psk_key", payload)

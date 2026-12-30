"""Exercise control payloads without changing a live router."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from bridge.domain.enums.router_brand import RouterBrand
from bridge.domain.models.router import Router
from bridge.infraestructure.adapters.routers.huawei import controls as huawei_ax2

ROUTER = Router("test", "Test", RouterBrand.HUAWEI, "AX2", "localhost", "admin", "secret", controls_enabled=True)


MAC = "AA:BB:CC:DD:EE:FF"


class FakeFirmware:
    def __init__(self):
        self.hosts = [
            {
                "ID": "7",
                "MACAddress": MAC,
                "ActualName": "Laptop",
                "DeviceMaxUpLoadRate": 0,
                "DeviceMaxDownLoadRate": 0,
                "DeviceDownRateEnable": False,
            }
        ]
        self.filters = [
            {
                "FrequencyBand": band,
                "ID": str(index),
                "MACAddressControlEnabled": True,
                "MacFilterPolicy": 0,
                "WMACAddresses": [],
                "BMACAddresses": [],
            }
            for index, band in enumerate(("2.4GHz", "5GHz"))
        ]
        self.reservations = []
        self.posts = []

    def request(self, path, payload=None):
        if payload is None:
            if path.endswith("HostInfo"):
                return deepcopy(self.hosts)
            if path.endswith("wlanfilterenhance"):
                return deepcopy(self.filters)
            if path.endswith("lan_ipaddressreserve"):
                return deepcopy(self.reservations)
            raise AssertionError(path)
        self.posts.append((path, deepcopy(payload)))
        data = payload["data"]
        if path.endswith("wlanfilterenhance"):
            for index, key in enumerate(("config2g", "config5g")):
                self.filters[index]["BMACAddresses"] = deepcopy(data[key]["BMacFilters"])
                self.filters[index]["WMACAddresses"] = deepcopy(data[key]["WMacFilters"])
        elif path.endswith("changedevicename"):
            self.hosts[0]["ActualName"] = data["data"][0]["ActualName"]
        elif path.endswith("qosclass_host"):
            self.hosts[0].update(
                {key: data[key] for key in ("DeviceMaxUpLoadRate", "DeviceMaxDownLoadRate", "DeviceDownRateEnable")}
            )
        elif path.endswith("lan_ipaddressreserve"):
            item = data["data"]
            if data["action"] == "create":
                self.reservations.append({**item, "ID": "3"})
            elif data["action"] == "update":
                self.reservations[0]["Yiaddr"] = item["Yiaddr"]
            elif data["action"] == "delete":
                self.reservations.clear()
        else:
            raise AssertionError(path)
        return {"errcode": 0}

    def connect(self, _router, action):
        return action(self.request, {"csrf_param": "p", "csrf_token": "t"})


class HuaweiControlTests(TestCase):
    def setUp(self):
        self.firmware = FakeFirmware()
        self.patcher = patch.object(huawei_ax2, "_control", self.firmware.connect)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_block_and_unblock_update_both_bands(self):
        self.assertTrue(huawei_ax2.set_blocked(ROUTER, MAC, True)["blocked"])
        self.assertEqual([len(item["BMACAddresses"]) for item in self.firmware.filters], [1, 1])
        self.assertFalse(huawei_ax2.set_blocked(ROUTER, MAC, False)["blocked"])
        self.assertEqual([len(item["BMACAddresses"]) for item in self.firmware.filters], [0, 0])
        self.assertEqual(self.firmware.posts[0][1]["csrf"], {"csrf_param": "p", "csrf_token": "t"})

    def test_rename_and_bandwidth_round_trip(self):
        self.assertEqual(huawei_ax2.rename_device(ROUTER, MAC, "Notebook")["name"], "Notebook")
        result = huawei_ax2.set_bandwidth(ROUTER, MAC, 500, 1000)
        self.assertEqual(result, {"uploadKbps": 500, "downloadKbps": 1000, "enabled": True})
        self.assertEqual(huawei_ax2.set_bandwidth(ROUTER, MAC, 0, 0)["enabled"], False)

    def test_reservation_create_update_delete(self):
        self.assertEqual(huawei_ax2.change_reservation(ROUTER, MAC, "192.168.3.50", "create")["action"], "create")
        self.assertEqual(huawei_ax2.change_reservation(ROUTER, MAC, "192.168.3.51", "update")["ip"], "192.168.3.51")
        self.assertEqual(huawei_ax2.change_reservation(ROUTER, MAC, None, "delete")["action"], "delete")
        self.assertEqual(self.firmware.reservations, [])

    def test_rejects_unsupported_filter_policy(self):
        self.firmware.filters[0]["MacFilterPolicy"] = 1
        with self.assertRaises(huawei_ax2.RouterProtocolError):
            huawei_ax2.set_blocked(ROUTER, MAC, True)
        self.assertEqual(self.firmware.posts, [])

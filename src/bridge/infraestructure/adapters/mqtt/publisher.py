import json
from dataclasses import asdict
from datetime import UTC, datetime

from bridge.infraestructure.adapters.mqtt.controls import control_configs
from bridge.infraestructure.adapters.mqtt.discovery import SENSORS, sensor_config, supported_sensor_keys


class MqttPublisher:
    def __init__(self, client, tracker=None):
        self.client = client
        self.tracker = tracker
        self.last_event = {}

    def publish_catalog(self, routers):
        catalog = {
            "routers": [
                {
                    "node": router.id.encode().hex(),
                    "name": router.name,
                    "brand": router.brand.value,
                    "model": router.model,
                    "host": router.host,
                    "port": router.port,
                    "controls_enabled": router.controls_enabled,
                }
                for router in routers
            ]
        }
        self.client.publish(
            "homeassistant/sensor/bridge/catalog/config",
            json.dumps(
                {
                    "name": "Roteadores Bridge",
                    "unique_id": "bridge_catalog",
                    "default_entity_id": "sensor.bridge_router_catalog",
                    "state_topic": "bridge/catalog",
                    "value_template": "{{ value_json.routers | count }}",
                    "json_attributes_topic": "bridge/catalog",
                }
            ),
        )
        self.client.publish("bridge/catalog", json.dumps(catalog))
        for router in routers:
            self.publish_discovery(router)

    def publish_discovered(self, candidates, routers):
        configured = {router.host for router in routers}
        available = [item for item in candidates if item["host"] not in configured]
        self.client.publish(
            "homeassistant/sensor/bridge/discovered/config",
            json.dumps(
                {
                    "name": "Roteadores encontrados",
                    "unique_id": "bridge_discovered_routers",
                    "default_entity_id": "sensor.bridge_discovered_routers",
                    "state_topic": "bridge/discovered",
                    "value_template": "{{ value_json.count }}",
                    "json_attributes_topic": "bridge/discovered",
                    "availability_topic": "bridge/availability",
                }
            ),
        )
        self.client.publish("bridge/discovered", json.dumps({"count": len(available), "routers": available}))

    def publish_discovery(self, router):
        node = router.id.encode().hex()
        for component, key in (("switch", "guest"), ("switch", "wifi"), ("text", "ssid")):
            self.client.publish(f"homeassistant/{component}/bridge_{node}/{key}/config", "")
        supported = supported_sensor_keys(router)
        for key in SENSORS:
            topic, config = sensor_config(router, key)
            self.client.publish(topic, json.dumps(config) if key in supported else "")
        for topic, config in control_configs(router):
            self.client.publish(topic, json.dumps(config))
        self.publish_control_availability(router)
        device = sensor_config(router, "status")[1]["device"]
        self.client.publish(
            f"homeassistant/sensor/bridge_{node}/operations/config",
            json.dumps(
                {
                    "name": "Operações agendadas",
                    "unique_id": f"bridge_{node}_operations",
                    "default_entity_id": f"sensor.bridge_{node}_operations",
                    "device": device,
                    "state_topic": f"bridge/{node}/operations",
                    "value_template": "{{ value_json.pending }}",
                    "json_attributes_topic": f"bridge/{node}/operations",
                    "availability_topic": "bridge/availability",
                    "entity_category": "diagnostic",
                }
            ),
        )
        if self.tracker is not None:
            node = router.id.encode().hex()
            device = sensor_config(router, "status")[1]["device"]
            for key, name in (("history", "Inventário histórico"), ("unapproved", "Dispositivos não aprovados")):
                self.client.publish(
                    f"homeassistant/sensor/bridge_{node}/{key}/config",
                    json.dumps(
                        {
                            "name": name,
                            "unique_id": f"bridge_{node}_{key}",
                            "default_entity_id": f"sensor.bridge_{node}_{key}",
                            "device": device,
                            "state_topic": f"bridge/{node}/history",
                            "value_template": "{{ value_json."
                            + ("known_count" if key == "history" else "unapproved_count")
                            + " }}",
                            "json_attributes_topic": f"bridge/{node}/history",
                            "availability_topic": "bridge/availability",
                            "entity_category": "diagnostic",
                        }
                    ),
                )
            self.publish_history(router)

    def publish_operations(self, router, operations):
        node = router.id.encode().hex()
        self.client.publish(
            f"bridge/{node}/operations",
            json.dumps(
                {"pending": sum(operation["status"] == "pending" for operation in operations), "operations": operations}
            ),
        )

    def publish_history(self, router):
        if self.tracker is not None:
            node = router.id.encode().hex()
            snapshot = self.tracker.snapshot(router.id)
            self.client.publish(f"bridge/{node}/history", json.dumps(snapshot))
            latest = max((event["id"] for event in snapshot["events"]), default=0)
            previous = self.last_event.get(router.id, latest)
            for event in reversed(snapshot["events"]):
                if event["id"] > previous:
                    self.client.publish(f"bridge/{node}/events", json.dumps(event), retain=False)
            self.last_event[router.id] = latest

    def publish(self, router, metric, devices):
        snapshot = None
        if self.tracker is not None:
            snapshot = self.tracker.record(
                router.id, devices, uptime=metric.uptime_seconds, active_list=metric.connected_devices_count is not None
            )
            self.publish_history(router)
        node = router.id.encode().hex()
        state = asdict(metric)
        state.update(manufacturer=router.brand.value, model=router.model, local_ip_address=router.host)
        state["collection_status"] = "ok"
        state["wifi_networks_count"] = len(metric.wifi_networks) if metric.wifi_networks is not None else None
        if snapshot is not None:
            active_list = metric.connected_devices_count is not None
            online = []
            for device in snapshot["devices"] if active_list else ():
                if device.get("presence") != "present":
                    continue
                connected_since = device.get("connected_since") or device.get("first_seen")
                try:
                    connected_seconds = max(
                        0, int((datetime.now(UTC) - datetime.fromisoformat(connected_since)).total_seconds())
                    )
                except (ValueError, TypeError):
                    connected_seconds = None
                online.append(
                    {
                        "mac": device["mac_address"],
                        "name": device.get("name"),
                        "ip": device.get("ip_address"),
                        "router": router.name,
                        "router_node": node,
                        "connected_since": connected_since,
                        "connected_seconds": connected_seconds,
                        "blocked": device.get("blocked"),
                    }
                )
            self.client.publish(
                f"bridge/{node}/online",
                json.dumps(
                    {
                        "count": len(online) if active_list else None,
                        "clients": online,
                        "truncated": False,
                        "supported": active_list,
                    }
                ),
            )
        self.client.publish(
            f"bridge/{node}/attributes",
            json.dumps({"devices": [asdict(device) for device in devices], "wifi_networks": metric.wifi_networks}),
        )
        state["observed_at"] = metric.observed_at.isoformat()
        self.client.publish(f"bridge/{node}/state", json.dumps(state))
        self.client.publish(f"bridge/{node}/availability", "online")

    def publish_settings(self, router, settings):
        dhcp = settings.get("dhcp") or {}
        wifi_2g = settings.get("wifi_2g") or {}
        wifi_5g = settings.get("wifi_5g") or {}
        guest = settings.get("guest") or {}
        payload = {
            "ssid_2g": wifi_2g.get("ssid"),
            "ssid_5g": wifi_5g.get("ssid"),
            "guest_ssid": guest.get("ssid"),
            "channel_2g": wifi_2g.get("channel"),
            "channel_5g": wifi_5g.get("channel"),
            "width_2g": wifi_2g.get("width"),
            "width_5g": wifi_5g.get("width"),
            "power_2g": wifi_2g.get("power"),
            "power_5g": wifi_5g.get("power"),
            "enabled_2g": wifi_2g.get("enabled"),
            "enabled_5g": wifi_5g.get("enabled"),
            "hidden_2g": wifi_2g.get("hidden"),
            "hidden_5g": wifi_5g.get("hidden"),
            "security_2g": wifi_2g.get("security"),
            "security_5g": wifi_5g.get("security"),
            "dns_primary": dhcp.get("dns_primary") or ("Padrão do roteador" if dhcp else None),
            "dns_secondary": dhcp.get("dns_secondary") or ("Padrão do roteador" if dhcp else None),
            "dhcp_enabled": dhcp.get("enabled"),
            "dhcp_start": dhcp.get("start"),
            "dhcp_end": dhcp.get("end"),
            "dhcp_gateway": dhcp.get("gateway"),
            "dhcp_lease_minutes": dhcp.get("lease_minutes"),
        }
        self.client.publish(f"bridge/{router.id.encode().hex()}/settings", json.dumps(payload))

    def publish_control_availability(self, router):
        node = router.id.encode().hex()
        self.client.publish(f"bridge/{node}/controls_availability", "online" if router.controls_enabled else "offline")

    def unavailable(self, router, reachable=False):
        if self.tracker is not None:
            self.tracker.record(router.id, reachable=reachable)
            self.publish_history(router)
        self.publish_control_availability(router)
        node = router.id.encode().hex()
        self.client.publish(
            f"bridge/{node}/online",
            json.dumps({"count": None, "clients": [], "truncated": False, "supported": False}),
        )
        self.client.publish(
            f"bridge/{node}/state",
            json.dumps(
                {
                    "status": "online" if reachable else "offline",
                    "collection_status": "pending",
                    "manufacturer": router.brand.value,
                    "model": router.model,
                    "local_ip_address": router.host,
                }
            ),
        )
        self.client.publish(f"bridge/{node}/availability", "online" if reachable else "offline")

import json
from dataclasses import asdict

from bridge.infraestructure.adapters.mqtt.controls import control_configs
from bridge.infraestructure.adapters.mqtt.discovery import SENSORS, sensor_config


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

    def publish_discovery(self, router):
        for key in SENSORS:
            topic, config = sensor_config(router, key)
            self.client.publish(topic, json.dumps(config))
        for topic, config in control_configs(router):
            self.client.publish(topic, json.dumps(config))
        self.publish_control_availability(router)
        node = router.id.encode().hex()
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
        if self.tracker is not None:
            self.tracker.record(
                router.id, devices, uptime=metric.uptime_seconds, active_list=metric.connected_devices_count is not None
            )
            self.publish_history(router)
        node = router.id.encode().hex()
        state = asdict(metric)
        state["collection_status"] = "ok"
        state["wifi_networks_count"] = len(metric.wifi_networks) if metric.wifi_networks is not None else None
        self.client.publish(
            f"bridge/{node}/attributes",
            json.dumps({"devices": [asdict(device) for device in devices], "wifi_networks": metric.wifi_networks}),
        )
        state["observed_at"] = metric.observed_at.isoformat()
        self.client.publish(f"bridge/{node}/state", json.dumps(state))
        self.client.publish(f"bridge/{node}/availability", "online")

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
            f"bridge/{node}/state",
            json.dumps({"status": "online" if reachable else "offline", "collection_status": "pending"}),
        )
        self.client.publish(f"bridge/{node}/availability", "online" if reachable else "offline")

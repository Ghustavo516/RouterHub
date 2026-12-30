import json
from dataclasses import asdict

from bridge.infraestructure.adapters.mqtt.controls import control_configs
from bridge.infraestructure.adapters.mqtt.discovery import SENSORS, sensor_config


class MqttPublisher:
    def __init__(self, client):
        self.client = client

    def publish_catalog(self, routers):
        catalog = {
            "routers": [
                {
                    "node": router.id.encode().hex(),
                    "name": router.name,
                    "brand": router.brand.value,
                    "model": router.model,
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

    def publish(self, router, metric, devices):
        node = router.id.encode().hex()
        state = asdict(metric)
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
        self.publish_control_availability(router)
        node = router.id.encode().hex()
        self.client.publish(f"bridge/{node}/state", json.dumps({"status": "online" if reachable else "offline"}))
        self.client.publish(f"bridge/{node}/availability", "online" if reachable else "offline")

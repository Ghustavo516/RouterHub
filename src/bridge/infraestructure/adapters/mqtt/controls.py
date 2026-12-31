"""Read-only MQTT button for requesting a fresh router poll."""

from bridge.infraestructure.adapters.mqtt.discovery import sensor_config


def control_configs(router):
    node = router.id.encode().hex()
    device_info = sensor_config(router, "status")[1]["device"]
    refresh = {
        "device": device_info,
        "name": "Atualizar dados",
        "unique_id": f"bridge_{node}_refresh",
        "command_topic": f"bridge/{node}/command",
        "payload_press": '{"action":"refresh"}',
        "availability_topic": "bridge/availability",
        "entity_category": "diagnostic",
    }
    yield f"homeassistant/button/bridge_{node}/refresh/config", refresh

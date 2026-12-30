"""Home Assistant controls; router mutations remain locked by configuration."""

import json

from bridge.infraestructure.adapters.mqtt.discovery import sensor_config


def control_configs(router):
    node = router.id.encode().hex()
    device_info = sensor_config(router, "status")[1]["device"]
    base = {
        "device": device_info,
        "command_topic": f"bridge/{node}/command",
        "retain": False,
        "availability": [
            {"topic": "bridge/availability"},
            {"topic": f"bridge/{node}/availability"},
            {"topic": f"bridge/{node}/controls_availability"},
        ],
        "availability_mode": "all",
    }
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
    model = router.model.lower().replace(" ", "").replace("-", "")
    if model in {"c60", "archerc60"}:
        config = {
            **base,
            "name": "Rede de convidados",
            "unique_id": f"bridge_{node}_guest",
            "state_topic": f"bridge/{node}/state",
            "value_template": "{{ 'ON' if value_json.guest_network_enabled else 'OFF' }}",
            "state_on": "ON",
            "state_off": "OFF",
            "payload_on": json.dumps({"action": "set_guest_network", "parameters": {"enabled": True}}),
            "payload_off": json.dumps({"action": "set_guest_network", "parameters": {"enabled": False}}),
        }
        yield f"homeassistant/switch/bridge_{node}/guest/config", config
    if model == "tlwr849n":
        config = {
            **base,
            "name": "Rádio Wi-Fi",
            "unique_id": f"bridge_{node}_wifi_enabled",
            "state_topic": f"bridge/{node}/state",
            "state_on": "ON",
            "state_off": "OFF",
            "value_template": "{{ 'ON' if value_json.wifi_enabled else 'OFF' }}",
            "payload_on": json.dumps({"action": "set_wifi_enabled", "parameters": {"enabled": True}}),
            "payload_off": json.dumps({"action": "set_wifi_enabled", "parameters": {"enabled": False}}),
        }
        yield f"homeassistant/switch/bridge_{node}/wifi/config", config
        name = {
            **base,
            "name": "Nome da rede Wi-Fi",
            "entity_category": "config",
            "unique_id": f"bridge_{node}_ssid",
            "state_topic": f"bridge/{node}/state",
            "min": 1,
            "max": 32,
            "value_template": "{{ (value_json.wifi_networks or [''])[0] }}",
            "command_template": '{"action":"rename_wifi_network","parameters":{"ssid":{{ value | tojson }}}}',
        }
        yield f"homeassistant/text/bridge_{node}/ssid/config", name

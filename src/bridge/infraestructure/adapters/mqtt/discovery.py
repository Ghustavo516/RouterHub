"""Home Assistant MQTT Discovery for read-only router sensors."""

SENSORS = {
    "collection_status": ("Leitura autenticada", None, None),
    "wifi_networks_count": ("Redes Wi-Fi", None, None),
    "dhcp_leases_count": ("Concessões DHCP", None, None),
    "firmware_version": ("Firmware", None, None),
    "hardware_version": ("Hardware", None, None),
    "status": ("Estado", None, None),
    "uptime_seconds": ("Tempo ligado", "s", "duration"),
    "connected_devices_count": ("Dispositivos conectados", None, None),
    "cpu_usage_percent": ("CPU", "%", None),
    "memory_usage_percent": ("Memória", "%", None),
    "wan_ip_address": ("IP WAN", None, None),
}


def sensor_config(router, key, prefix="bridge"):
    name, unit, device_class = SENSORS[key]
    node = router.id.encode().hex()
    config = {
        "name": name,
        "default_entity_id": f"sensor.bridge_{node}_{key}",
        "unique_id": f"bridge_{node}_{key}",
        "state_topic": f"{prefix}/{node}/state",
        "value_template": "{{ value_json.get('" + key + "') }}",
        "availability": [{"topic": f"{prefix}/availability"}],
        "device": {
            "identifiers": [f"bridge_{node}"],
            "name": router.name,
            "manufacturer": router.brand.value,
            "model": router.model,
        },
    }
    if key in {"connected_devices_count", "dhcp_leases_count", "wifi_networks_count"}:
        config["json_attributes_topic"] = f"{prefix}/{node}/attributes"
    if key not in {"status", "collection_status"}:
        config["availability"].append({"topic": f"{prefix}/{node}/availability"})
        config["availability_mode"] = "all"
    if key in {"firmware_version", "hardware_version", "collection_status"}:
        config["entity_category"] = "diagnostic"
    if unit:
        config["unit_of_measurement"] = unit
        config["state_class"] = "measurement"
    if device_class:
        config["device_class"] = device_class
    return f"homeassistant/sensor/bridge_{node}/{key}/config", config

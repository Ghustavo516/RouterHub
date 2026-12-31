"""Home Assistant MQTT Discovery for read-only router sensors."""

SENSORS = {
    "overview": ("Resumo", None, None),
    "manufacturer": ("Fabricante", None, None),
    "model": ("Modelo", None, None),
    "local_ip_address": ("IP local", None, None),
    "ssid": ("SSID", None, None),
    "ssid_2g": ("SSID 2,4 GHz", None, None),
    "ssid_5g": ("SSID 5 GHz", None, None),
    "guest_ssid": ("SSID de convidados", None, None),
    "channel_2g": ("Canal 2,4 GHz", None, None),
    "channel_5g": ("Canal 5 GHz", None, None),
    "width_2g": ("Largura 2,4 GHz", None, None),
    "width_5g": ("Largura 5 GHz", None, None),
    "power_2g": ("Potência 2,4 GHz", None, None),
    "power_5g": ("Potência 5 GHz", None, None),
    "enabled_2g": ("Rádio 2,4 GHz", None, None),
    "enabled_5g": ("Rádio 5 GHz", None, None),
    "hidden_2g": ("SSID oculto 2,4 GHz", None, None),
    "hidden_5g": ("SSID oculto 5 GHz", None, None),
    "security_2g": ("Segurança 2,4 GHz", None, None),
    "security_5g": ("Segurança 5 GHz", None, None),
    "guest_network_enabled": ("Rede de convidados", None, None),
    "dns_primary": ("DNS DHCP primário", None, None),
    "dns_secondary": ("DNS DHCP secundário", None, None),
    "dhcp_enabled": ("Servidor DHCP", None, None),
    "dhcp_start": ("Início DHCP", None, None),
    "dhcp_end": ("Fim DHCP", None, None),
    "dhcp_gateway": ("Gateway DHCP", None, None),
    "dhcp_lease_minutes": ("Duração DHCP", "min", None),
    "online_clients": ("Clientes online", None, None),
    "collection_status": ("Leitura autenticada", None, None),
    "wifi_networks_count": ("Redes Wi-Fi", None, None),
    "dhcp_leases_count": ("Concessões DHCP", None, None),
    "firmware_version": ("Firmware", None, None),
    "hardware_version": ("Hardware", None, None),
    "status": ("Estado", None, None),
    "uptime_seconds": ("Tempo ligado", None, None),
    "connected_devices_count": ("Dispositivos conectados", None, None),
    "cpu_usage_percent": ("CPU", "%", None),
    "memory_usage_percent": ("Memória", "%", None),
    "wan_ip_address": ("IP WAN", None, None),
    "wan_gateway": ("Gateway WAN", None, None),
    "wan_dns_servers": ("DNS WAN", None, None),
    "wan_connection_status": ("Conexão WAN", None, None),
    "wan_connection_type": ("Tipo de conexão WAN", None, None),
    "wan_subnet_mask": ("Máscara WAN", None, None),
    "wan_mac_address": ("MAC WAN", None, None),
    "wan_mtu": ("MTU WAN", None, None),
    "ipv6_address": ("IPv6 WAN", None, None),
    "ipv6_gateway": ("Gateway IPv6", None, None),
    "ipv6_dns_servers": ("DNS IPv6", None, None),
    "lan_mac_address": ("MAC LAN", None, None),
    "lan_subnet_mask": ("Máscara LAN", None, None),
}


BASE_SENSORS = {"overview", "manufacturer", "model", "local_ip_address", "status", "collection_status"}
MODEL_SENSORS = {
    "ax2": {
        "ssid",
        "ssid_2g",
        "ssid_5g",
        "guest_ssid",
        "channel_2g",
        "channel_5g",
        "width_2g",
        "width_5g",
        "enabled_2g",
        "enabled_5g",
        "hidden_2g",
        "hidden_5g",
        "security_2g",
        "security_5g",
        "guest_network_enabled",
        "dns_primary",
        "dns_secondary",
        "dhcp_enabled",
        "dhcp_start",
        "dhcp_end",
        "dhcp_gateway",
        "dhcp_lease_minutes",
        "online_clients",
        "wifi_networks_count",
        "firmware_version",
        "hardware_version",
        "uptime_seconds",
        "connected_devices_count",
        "wan_ip_address",
        "wan_gateway",
        "wan_dns_servers",
        "wan_connection_status",
        "wan_connection_type",
        "wan_subnet_mask",
        "wan_mtu",
        "ipv6_address",
        "ipv6_gateway",
        "ipv6_dns_servers",
    },
    "c60": {
        "ssid",
        "ssid_2g",
        "ssid_5g",
        "guest_ssid",
        "channel_2g",
        "channel_5g",
        "width_2g",
        "width_5g",
        "enabled_2g",
        "enabled_5g",
        "hidden_2g",
        "hidden_5g",
        "security_2g",
        "security_5g",
        "guest_network_enabled",
        "dns_primary",
        "dns_secondary",
        "dhcp_enabled",
        "dhcp_start",
        "dhcp_end",
        "dhcp_gateway",
        "dhcp_lease_minutes",
        "online_clients",
        "wifi_networks_count",
        "connected_devices_count",
        "cpu_usage_percent",
        "memory_usage_percent",
        "wan_ip_address",
        "wan_mac_address",
        "lan_mac_address",
        "lan_subnet_mask",
        "power_2g",
        "power_5g",
    },
    "tlwr849n": {
        "ssid",
        "wifi_networks_count",
        "dhcp_leases_count",
        "firmware_version",
        "hardware_version",
        "uptime_seconds",
        "wan_ip_address",
        "ssid_2g",
        "channel_2g",
        "width_2g",
    },
    "mikrotik_rest": {
        "uptime_seconds",
        "cpu_usage_percent",
        "memory_usage_percent",
        "firmware_version",
        "hardware_version",
        "dhcp_leases_count",
    },
    "openwrt_ubus": {
        "uptime_seconds",
        "memory_usage_percent",
        "firmware_version",
        "hardware_version",
        "dhcp_leases_count",
    },
}


def supported_sensor_keys(router):
    model = router.model.lower().replace(" ", "").replace("-", "")
    aliases = {"archerc60": "c60", "huawei_ax2": "ax2", "tplink_luci": "c60", "tplink_wr849n": "tlwr849n"}
    protocol = aliases.get(router.protocol, router.protocol) if router.protocol != "auto" else aliases.get(model, model)
    if router.protocol == "auto" and router.brand.value in {"mikrotik", "openwrt"}:
        protocol = f"{router.brand.value}_{'rest' if router.brand.value == 'mikrotik' else 'ubus'}"
    return BASE_SENSORS | MODEL_SENSORS.get(protocol, set())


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
    if key in {
        "dns_primary",
        "dns_secondary",
        "dhcp_enabled",
        "dhcp_start",
        "dhcp_end",
        "dhcp_gateway",
        "dhcp_lease_minutes",
        "ssid_2g",
        "ssid_5g",
        "guest_ssid",
        "channel_2g",
        "channel_5g",
        "width_2g",
        "width_5g",
        "power_2g",
        "power_5g",
        "enabled_2g",
        "enabled_5g",
        "hidden_2g",
        "hidden_5g",
        "security_2g",
        "security_5g",
    }:
        config["state_topic"] = f"{prefix}/{node}/settings"
    if key == "online_clients":
        config["state_topic"] = f"{prefix}/{node}/online"
        config["json_attributes_topic"] = f"{prefix}/{node}/online"
        config["value_template"] = "{{ value_json.count }}"
    if key == "ssid":
        config["value_template"] = "{{ (value_json.get('wifi_networks') or [''])[0] }}"
    if key == "uptime_seconds":
        config["value_template"] = (
            "{% set seconds = value_json.get('uptime_seconds') %}"
            "{{ ((seconds // 3600) | int) ~ ' h ' ~ (((seconds % 3600) // 60) | int) ~ ' min' "
            "if seconds is number else '' }}"
        )
    if key == "overview":
        config["value_template"] = "{{ value_json.status }}"
        config["json_attributes_topic"] = f"{prefix}/{node}/state"
    if key in {"connected_devices_count", "dhcp_leases_count", "wifi_networks_count"}:
        config["json_attributes_topic"] = f"{prefix}/{node}/attributes"
    if key not in {"status", "collection_status", "manufacturer", "model", "local_ip_address"}:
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

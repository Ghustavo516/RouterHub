"""Generate a native Lovelace dashboard from the configured routers."""

import json
from pathlib import Path

import yaml

from bridge.infraestructure.adapters.mqtt.discovery import supported_sensor_keys


def _control(router, action, label, parameters=None, icon="mdi:router-wireless"):
    return {
        "type": "button",
        "name": label,
        "icon": icon,
        "action_name": "Executar",
        "tap_action": {
            "action": "perform-action",
            "perform_action": "bridge_admin.command",
            "data": {"node": router.id.encode().hex(), "action": action, **(parameters or {})},
            "confirmation": {"text": f"{label} em {router.name}?"},
        },
    }


def build_dashboard(routers, entity_ids=None):
    entity_ids = entity_ids or {}
    client_entities = {
        router.id.encode().hex(): entity_ids.get(
            f"bridge_{router.id.encode().hex()}_online_clients",
            f"sensor.bridge_{router.id.encode().hex()}_online_clients",
        )
        for router in routers
    }
    sections = []
    details = []
    for router in routers:
        node = router.id.encode().hex()
        prefix = f"sensor.bridge_{node}_"
        supported = supported_sensor_keys(router)
        summary = (
            ("status", "Estado"),
            ("manufacturer", "Fabricante"),
            ("model", "Modelo"),
            ("local_ip_address", "IP local"),
            ("wan_ip_address", "IP WAN"),
            ("ssid", "Wi-Fi"),
            ("online_clients", "Clientes online"),
            ("guest_network_enabled", "Rede de convidados"),
            ("uptime_seconds", "Tempo ligado"),
        )
        model = router.model.lower().replace(" ", "").replace("-", "")
        guest_control = router.controls_enabled and model in {"ax2", "c60", "archerc60"}
        entities = []
        for key, name in summary:
            if key not in supported:
                continue
            if key == "status":
                entities.append(
                    {"type": "custom:bridge-status-row", "entity": entity_ids.get(f"bridge_{node}_{key}", prefix + key)}
                )
            elif key == "guest_network_enabled" and guest_control:
                guest_entity = entity_ids.get(f"bridge_{node}_{key}", prefix + key)
                for state, enabled, label, icon in (
                    ("False", True, "Ativar", "mdi:wifi"),
                    ("True", False, "Desativar", "mdi:wifi-off"),
                ):
                    control = _control(
                        router,
                        "set_guest_network",
                        f"{label} convidados",
                        {"parameters": {"enabled": enabled}},
                        icon,
                    )
                    control["name"] = "Rede de convidados"
                    control["action_name"] = label
                    entities.append(
                        {
                            "type": "conditional",
                            "conditions": [{"entity": guest_entity, "state": state}],
                            "row": control,
                        }
                    )
            else:
                entities.append({"entity": entity_ids.get(f"bridge_{node}_{key}", prefix + key), "name": name})
        if router.controls_enabled:
            entities.append(
                _control(
                    router,
                    "reboot",
                    "Solicitar reinício",
                    {"parameters": {"confirmation": "REINICIAR"}},
                    "mdi:restart",
                )
            )
        sections.append(
            {
                "type": "grid",
                "cards": [
                    {"type": "entities", "title": router.name, "entities": entities, "show_header_toggle": False}
                ],
            }
        )
        detail_fields = (
            ("firmware_version", "Firmware"),
            ("hardware_version", "Hardware"),
            ("ssid_2g", "SSID 2,4 GHz"),
            ("ssid_5g", "SSID 5 GHz"),
            ("channel_2g", "Canal 2,4 GHz"),
            ("channel_5g", "Canal 5 GHz"),
            ("dns_primary", "DNS primário"),
            ("dns_secondary", "DNS secundário"),
            ("dhcp_enabled", "Servidor DHCP"),
            ("dhcp_start", "Início DHCP"),
            ("dhcp_end", "Fim DHCP"),
        )
        router_details = [
            {"entity": entity_ids.get(f"bridge_{node}_{key}", prefix + key), "name": name}
            for key, name in detail_fields
            if key in supported
        ]
        if router.controls_enabled and model == "ax2":
            router_details.append("input_text.bridge_client_mac")
            for action, label, icon in (
                ("block_device", "Bloquear cliente", "mdi:lan-disconnect"),
                ("unblock_device", "Liberar cliente", "mdi:lan-connect"),
            ):
                router_details.append(
                    _control(router, action, label, {"mac_entity": "input_text.bridge_client_mac"}, icon)
                )
        if router_details:
            details.append({"type": "entities", "title": router.name, "entities": router_details})
    sections.append(
        {
            "type": "grid",
            "column_span": 3,
            "cards": [
                {
                    "type": "custom:bridge-clients-card",
                    "grid_options": {"columns": "full"},
                    "catalog": entity_ids.get("bridge_catalog", "sensor.bridge_router_catalog"),
                    "client_entities": client_entities,
                }
            ],
        }
    )
    views = [
        {
            "title": "Roteadores",
            "path": "roteadores",
            "icon": "mdi:router-network",
            "type": "sections",
            "max_columns": 3,
            "sections": sections,
        },
    ]
    if details:
        views.append({"title": "Detalhes", "path": "detalhes", "icon": "mdi:information-outline", "cards": details})
    return {
        "title": "Bridge",
        "views": views,
    }


def write_dashboard(routers, path: Path, registry_path: Path | None = None):
    entity_ids = {}
    if registry_path is not None:
        try:
            registry = json.loads(registry_path.read_text())
            entity_ids = {
                entity["unique_id"]: entity["entity_id"]
                for entity in registry["data"]["entities"]
                if entity.get("platform") == "mqtt" and entity.get("unique_id", "").startswith("bridge_")
            }
        except (OSError, ValueError, KeyError, TypeError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        yaml.safe_dump(build_dashboard(routers, entity_ids), allow_unicode=True, sort_keys=False, width=110)
    )
    temporary.replace(path)

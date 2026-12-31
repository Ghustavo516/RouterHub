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
    controls = []
    for router in routers:
        node = router.id.encode().hex()
        prefix = f"sensor.bridge_{node}_"
        supported = supported_sensor_keys(router)
        summary = (
            ("overview", "Estado"),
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
        entities = [
            {"entity": entity_ids.get(f"bridge_{node}_{key}", prefix + key), "name": name}
            for key, name in summary
            if key in supported and (key != "guest_network_enabled" or not guest_control)
        ]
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
        cards = [{"type": "entities", "title": router.name, "entities": entities, "show_header_toggle": False}]
        if guest_control and "guest_network_enabled" in supported:
            guest_entity = entity_ids.get(f"bridge_{node}_guest_network_enabled", prefix + "guest_network_enabled")
            for state, enabled, label, icon, color in (
                ("False", True, "Ativar", "mdi:wifi", "blue"),
                ("True", False, "Desativar", "mdi:wifi-off", "red"),
            ):
                cards.append(
                    {
                        "type": "conditional",
                        "conditions": [{"condition": "state", "entity": guest_entity, "state": state}],
                        "card": {
                            "type": "heading",
                            "heading": "Rede de convidados",
                            "heading_style": "subtitle",
                            "badges": [
                                {
                                    "type": "button",
                                    "text": label,
                                    "icon": icon,
                                    "color": color,
                                    "tap_action": _control(
                                        router,
                                        "set_guest_network",
                                        f"{label} convidados",
                                        {"parameters": {"enabled": enabled}},
                                    )["tap_action"],
                                }
                            ],
                        },
                    }
                )
        sections.append(
            {
                "type": "grid",
                "cards": cards,
            }
        )
        router_controls = []
        if router.controls_enabled and model in {"ax2", "c60", "archerc60"}:
            router_controls.extend(
                _control(
                    router,
                    "set_guest_network",
                    label,
                    {"parameters": {"enabled": enabled}},
                    "mdi:wifi" if enabled else "mdi:wifi-off",
                )
                for enabled, label in ((True, "Ativar convidados"), (False, "Desativar convidados"))
            )
        if router.controls_enabled and model == "ax2":
            router_controls.insert(0, "input_text.bridge_client_mac")
            for action, label, icon in (
                ("block_device", "Bloquear cliente", "mdi:lan-disconnect"),
                ("unblock_device", "Liberar cliente", "mdi:lan-connect"),
            ):
                router_controls.append(
                    _control(router, action, label, {"mac_entity": "input_text.bridge_client_mac"}, icon)
                )
        if router_controls:
            controls.append({"type": "entities", "title": router.name, "entities": router_controls})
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
    if controls:
        views.append({"title": "Controles", "path": "controles", "icon": "mdi:network", "cards": controls})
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

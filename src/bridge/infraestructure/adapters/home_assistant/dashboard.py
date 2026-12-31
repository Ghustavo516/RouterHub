"""Generate a native Lovelace dashboard from the configured routers."""

import json
from pathlib import Path

import yaml

from bridge.infraestructure.adapters.mqtt.discovery import supported_sensor_keys


class Literal(str):
    pass


def _literal(dumper, value):
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")


yaml.SafeDumper.add_representer(Literal, _literal)


CLIENTS_CARD = Literal("""{% set routers = state_attr('sensor.bridge_router_catalog', 'routers') or [] %}
{% set ns = namespace(found=false) %}
{% for router in routers %}
  {% set entity = 'sensor.bridge_' ~ router.node ~ '_online_clients' %}
  {% set clients = state_attr(entity, 'clients') or [] %}
  {% if states(entity) in ['unavailable', 'unknown'] %}{% set clients = [] %}{% endif %}
  {% if clients %}
    {% set ns.found = true %}
**{{ router.name | e }}**
{% for client in clients %}
- **{{ (client.name or client.mac) | e }}** · `{{ client.mac }}` · {{ (client.ip or 'IP indisponível') | e }}
  Conectado desde {{ as_local(as_datetime(client.connected_since)).strftime('%d/%m/%Y %H:%M') }}
{% endfor %}
  {% endif %}
{% endfor %}
{% if not ns.found %}Nenhum cliente online foi confirmado na última leitura.{% endif %}
""")
DISCOVERED_CARD = Literal("""{% set routers = state_attr('sensor.bridge_discovered_routers', 'routers') or [] %}
{% if routers %}
{% for router in routers %}
- **{{ router.host }}** · {{ router.model | e }} · {{ router.brand | e }}
{% endfor %}
{% else %}Nenhum roteador adicional anunciou UPnP/SSDP na rede local.{% endif %}
""")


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
    clients_content = CLIENTS_CARD.replace(
        "sensor.bridge_router_catalog", entity_ids.get("bridge_catalog", "sensor.bridge_router_catalog")
    )
    for router in routers:
        node = router.id.encode().hex()
        default_id = f"sensor.bridge_{node}_online_clients"
        clients_content = clients_content.replace(
            default_id, entity_ids.get(f"bridge_{node}_online_clients", default_id)
        )
    cards = []
    controls = []
    for router in routers:
        node = router.id.encode().hex()
        prefix = f"sensor.bridge_{node}_"
        supported = supported_sensor_keys(router)
        information = (
            ("overview", "Estado"),
            ("manufacturer", "Fabricante"),
            ("model", "Modelo"),
            ("local_ip_address", "IP local"),
            ("wan_ip_address", "IP WAN"),
            ("wan_gateway", "Gateway WAN"),
            ("wan_dns_servers", "DNS WAN"),
            ("wan_connection_status", "Conexão WAN"),
            ("wan_connection_type", "Tipo de conexão WAN"),
            ("wan_subnet_mask", "Máscara WAN"),
            ("wan_mac_address", "MAC WAN"),
            ("wan_mtu", "MTU WAN"),
            ("ipv6_address", "IPv6 WAN"),
            ("ipv6_gateway", "Gateway IPv6"),
            ("ipv6_dns_servers", "DNS IPv6"),
            ("lan_mac_address", "MAC LAN"),
            ("lan_subnet_mask", "Máscara LAN"),
            ("firmware_version", "Firmware"),
            ("hardware_version", "Hardware"),
            ("uptime_seconds", "Tempo ligado"),
            ("connected_devices_count", "Dispositivos conectados"),
            ("online_clients", "Clientes online"),
            ("dhcp_leases_count", "Concessões DHCP"),
            ("cpu_usage_percent", "CPU"),
            ("memory_usage_percent", "Memória"),
        )
        network = (
            ("ssid_2g", "SSID 2,4 GHz"),
            ("ssid_5g", "SSID 5 GHz"),
            ("channel_2g", "Canal 2,4 GHz"),
            ("channel_5g", "Canal 5 GHz"),
            ("width_2g", "Largura 2,4 GHz"),
            ("width_5g", "Largura 5 GHz"),
            ("power_2g", "Potência 2,4 GHz"),
            ("power_5g", "Potência 5 GHz"),
            ("enabled_2g", "Rádio 2,4 GHz"),
            ("enabled_5g", "Rádio 5 GHz"),
            ("hidden_2g", "SSID oculto 2,4 GHz"),
            ("hidden_5g", "SSID oculto 5 GHz"),
            ("security_2g", "Segurança 2,4 GHz"),
            ("security_5g", "Segurança 5 GHz"),
            ("guest_network_enabled", "Rede de convidados"),
            ("guest_ssid", "SSID de convidados"),
            ("dhcp_enabled", "Servidor DHCP"),
            ("dhcp_start", "Início DHCP"),
            ("dhcp_end", "Fim DHCP"),
            ("dhcp_gateway", "Gateway DHCP"),
            ("dhcp_lease_minutes", "Duração DHCP"),
            ("dns_primary", "DNS primário"),
            ("dns_secondary", "DNS secundário"),
        )
        for title, fields in ((router.name, information), (f"{router.name} · Rede", network)):
            entities = [
                {"entity": entity_ids.get(f"bridge_{node}_{key}", prefix + key), "name": name}
                for key, name in fields
                if key in supported
            ]
            if entities:
                cards.append({"type": "entities", "title": title, "entities": entities, "show_header_toggle": False})
        model = router.model.lower().replace(" ", "").replace("-", "")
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
    cards.append(
        {
            "type": "markdown",
            "title": "Dispositivos conectados",
            "entity_id": [
                entity_ids.get(
                    f"bridge_{router.id.encode().hex()}_online_clients",
                    f"sensor.bridge_{router.id.encode().hex()}_online_clients",
                )
                for router in routers
            ]
            + [entity_ids.get("bridge_catalog", "sensor.bridge_router_catalog")],
            "content": clients_content,
        }
    )
    cards.append(
        {
            "type": "markdown",
            "title": "Roteadores encontrados sem cadastro",
            "entity_id": entity_ids.get("bridge_discovered_routers", "sensor.bridge_discovered_routers"),
            "content": DISCOVERED_CARD.replace(
                "sensor.bridge_discovered_routers",
                entity_ids.get("bridge_discovered_routers", "sensor.bridge_discovered_routers"),
            ),
        }
    )
    views = [{"title": "Roteadores", "path": "roteadores", "icon": "mdi:router-network", "cards": cards}]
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

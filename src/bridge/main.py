import argparse
import math
import os
import time
from pathlib import Path

from bridge.domain.execeptions.router_error import RouterError
from bridge.infraestructure.adapters.home_assistant.dashboard import write_dashboard
from bridge.infraestructure.adapters.routers.discovery import discover_routers
from bridge.infraestructure.configuration.bridge_configuration import BridgeConfiguration


def main() -> int:
    parser = argparse.ArgumentParser(description="Bridge — integração local de roteadores.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/routers.local.yaml"),
        help="Caminho do arquivo privado de roteadores.",
    )

    parser.add_argument("--once", action="store_true", help="Consulta os roteadores uma vez, sem MQTT.")
    parser.add_argument("--mqtt", action="store_true", help="Publica no broker exclusivo do Bridge.")
    parser.add_argument("--interval", type=float, default=60, help="Intervalo de coleta em segundos (mínimo 10).")
    arguments = parser.parse_args()
    if arguments.interval < 10 or not math.isfinite(arguments.interval):
        parser.error("O intervalo deve ser finito e maior ou igual a 10 segundos.")

    discovered = discover_routers() if os.environ.get("BRIDGE_DISCOVERY", "true").lower() != "false" else ()
    try:
        configuration = BridgeConfiguration(arguments.config, discovered)
    except ValueError as error:
        parser.exit(2, f"Erro de configuração: {error}\n")

    routers = configuration.list_routers.execute()
    dashboard_path = os.environ.get("BRIDGE_DASHBOARD_PATH")
    if dashboard_path and arguments.mqtt:
        registry_path = os.environ.get("BRIDGE_HA_ENTITY_REGISTRY")
        write_dashboard(routers, Path(dashboard_path), Path(registry_path) if registry_path else None)
    if not arguments.once and not arguments.mqtt:
        print(f"Configuração válida: {len(routers)} roteador(es).")
        return 0

    from bridge.application.usecases.control_router import ControlRouter
    from bridge.application.usecases.poll_routers import PollRouters
    from bridge.infraestructure.adapters.mqtt.client import MqttClient
    from bridge.infraestructure.adapters.mqtt.publisher import MqttPublisher
    from bridge.infraestructure.adapters.mqtt.subscriber import MqttSubscriber
    from bridge.infraestructure.adapters.routers.router_control_gateway import RouterControlGateway

    class ConsolePublisher:
        def publish(self, router, metric, devices):
            print(f"{router.model}: consulta concluída; {len(devices)} registro(s); estado {metric.status.value}.")

        def unavailable(self, router, reachable=False):
            print("Consulta indisponível: conexão, autenticação ou firmware incompatível.")

    client = None
    subscriber = None
    scheduler = None
    history_store = None
    settings_reader = None
    last_settings_at = {}
    try:
        publisher = ConsolePublisher()
        if arguments.mqtt:
            from bridge.application.usecases.track_network import TrackNetwork
            from bridge.infraestructure.adapters.persistence.sqlite_history_store import SqliteHistoryStore

            history_store = SqliteHistoryStore(Path(os.environ.get("BRIDGE_HISTORY_PATH", "data/history.sqlite3")))
            tracker = TrackNetwork(history_store)
            from bridge.application.usecases.network_diagnostics import NetworkDiagnostics
            from bridge.application.usecases.schedule_operations import ScheduleOperations
            from bridge.infraestructure.adapters.diagnostics.network_diagnostics import LocalNetworkDiagnostics
            from bridge.infraestructure.adapters.persistence.sqlite_operation_store import SqliteOperationStore

            client = MqttClient()
            publisher = MqttPublisher(client, tracker)
            controls = ControlRouter(configuration.router_repository, RouterControlGateway())
            settings_reader = controls.gateway
            scheduler = ScheduleOperations(
                SqliteOperationStore(history_store.connection),
                controls,
                configuration.router_repository,
                publisher,
                tracker,
            )
            subscriber = MqttSubscriber(
                configuration.router_repository,
                controls,
                configuration.router_gateway,
                publisher,
                client,
                tracker=tracker,
                scheduler=scheduler,
                diagnostics=NetworkDiagnostics(LocalNetworkDiagnostics()),
            )
            client.set_command_handler(subscriber.on_message)
            client.connect()
            publisher.publish_catalog(routers)
            publisher.publish_discovered(discovered, routers)
            for router in routers:
                scheduler.publish(router.id)
        poll = PollRouters(configuration.router_repository, configuration.router_gateway, publisher)
        suspended_models = os.environ.get("BRIDGE_SUSPEND_MODELS", "").split(",")
        for router in routers:
            if router.model in suspended_models:
                poll.suspend_authentication(router.id)
        while True:
            results = poll.execute()
            if settings_reader is not None:
                for router, success in zip(routers, results, strict=True):
                    if not success:
                        last_settings_at.pop(router.id, None)
                        continue
                    if time.monotonic() - last_settings_at.get(router.id, -300) < 300:
                        continue
                    try:
                        publisher.publish_settings(router, settings_reader.read_settings(router))
                        last_settings_at[router.id] = time.monotonic()
                    except (RouterError, ValueError, TypeError, KeyError):
                        last_settings_at[router.id] = time.monotonic()
            if arguments.once:
                return 0 if all(results) else 1
            deadline = time.monotonic() + arguments.interval
            while time.monotonic() < deadline:
                if subscriber is not None:
                    subscriber.process_pending()
                if scheduler is not None:
                    scheduler.tick()
                time.sleep(0.2)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError):
        print("Não foi possível conectar ou publicar no broker exclusivo do Bridge.")
        return 1
    finally:
        if client is not None:
            client.close()
        if history_store is not None:
            history_store.close()


if __name__ == "__main__":
    raise SystemExit(main())

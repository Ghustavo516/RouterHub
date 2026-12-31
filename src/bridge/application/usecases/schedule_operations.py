from datetime import UTC, datetime, timedelta

from bridge.domain.execeptions.router_error import RouterError

SCHEDULED_ACTIONS = {"set_wifi_enabled", "set_guest_network", "block_device", "unblock_device", "limit_bandwidth"}


class ScheduleOperations:
    def __init__(self, store, controls, repository, publisher, tracker=None, clock=None):
        self.store, self.controls, self.repository, self.publisher, self.tracker = (
            store,
            controls,
            repository,
            publisher,
            tracker,
        )
        self.clock = clock or (lambda: datetime.now(UTC))

    def create(self, router_id, action, parameters, execute_at):
        if action not in SCHEDULED_ACTIONS:
            raise ValueError("Esta ação não pode ser agendada.")
        self.controls.validate(router_id, action, parameters)
        if not isinstance(execute_at, str):
            raise ValueError("Data de agendamento inválida.")
        when = datetime.fromisoformat(execute_at)
        if when.tzinfo is None or not self.clock() + timedelta(minutes=1) <= when <= self.clock() + timedelta(days=30):
            raise ValueError("Agende entre um minuto e 30 dias no futuro, com fuso horário.")
        identifier = self.store.create(router_id, action, parameters, when.astimezone(UTC).isoformat())
        self.publish(router_id)
        return identifier

    def cancel(self, router_id, identifier):
        if not isinstance(identifier, str) or len(identifier) != 32:
            raise ValueError("Identificador de agendamento inválido.")
        self.store.cancel(router_id, identifier)
        self.publish(router_id)

    def reboot_all(self, confirmation):
        if confirmation != "REINICIAR TODOS":
            raise ValueError("Digite REINICIAR TODOS para confirmar.")
        routers = sorted(self.repository.list_all(), key=lambda router: router.id == "principal")
        if not routers:
            raise ValueError("Nenhum roteador cadastrado.")
        for router in routers:
            self.controls.validate(router.id, "reboot", {"confirmation": "REINICIAR"})
            if self.store.active_reboot(router.id):
                raise ValueError("Um roteador já tem uma reinicialização em andamento.")
        now = self.clock().astimezone(UTC)
        operations = [
            (router.id, "reboot", {"confirmation": "REINICIAR"}, (now + timedelta(seconds=index)).isoformat())
            for index, router in enumerate(routers)
        ]
        identifiers = self.store.create_batch(operations)
        for router in routers:
            self.publish(router.id)
        return {
            "queued": True,
            "ids": identifiers,
            "message": "Reinicialização dos roteadores enfileirada. Acompanhe as solicitações em cada equipamento.",
        }

    def reboot_one(self, router_id, confirmation):
        parameters = {"confirmation": confirmation}
        self.controls.validate(router_id, "reboot", parameters)
        existing = self.store.active_reboot(router_id)
        if existing:
            return {
                "queued": True,
                "ids": [existing],
                "message": "Este roteador já tem uma solicitação em andamento.",
            }
        identifier = self.store.create(router_id, "reboot", parameters, self.clock().astimezone(UTC).isoformat())
        self.publish(router_id)
        return {
            "queued": True,
            "ids": [identifier],
            "message": "Reinicialização enfileirada. Acompanhe a solicitação e o retorno deste roteador.",
        }

    def publish(self, router_id):
        router = self.repository.find_by_id(router_id)
        if router is not None:
            self.publisher.publish_operations(router, self.store.list(router_id))

    def tick(self):
        now = self.clock()
        for operation in self.store.due(now.astimezone(UTC).isoformat()):
            router_id = operation["router"]
            if now - datetime.fromisoformat(operation["execute_at"]) > timedelta(minutes=5):
                status, detail = "expired", "Horário ultrapassado; operação não executada."
            else:
                try:
                    result = self.controls.execute(router_id, operation["action"], operation["parameters"])
                    if isinstance(result, dict) and result.get("accepted") is True:
                        status, detail = "accepted", "Solicitação aceita; aguardando evidência de reinicialização."
                    else:
                        status, detail = "succeeded", "Operação confirmada pelo adaptador."
                except (RouterError, ValueError, KeyError, TypeError):
                    status, detail = "failed", "Operação não confirmada; não haverá repetição automática."
            self.store.finish(operation["id"], status, detail)
            if self.tracker is not None:
                self.tracker.audit(router_id, operation["action"], status in {"succeeded", "accepted"})
                router = self.repository.find_by_id(router_id)
                if router is not None:
                    self.publisher.publish_history(router)
            self.publish(router_id)
        for operation in self.store.awaiting_reboot():
            since = datetime.fromisoformat(operation["execute_at"])
            events = self.tracker.store.events(operation["router"]) if self.tracker is not None else []
            kinds = {event["kind"] for event in events if datetime.fromisoformat(event["at"]) >= since}
            if "uptime_reset" in kinds or {"router_offline", "router_online"} <= kinds:
                detail = "Retorno após reinicialização observado pelo Bridge."
                self.store.finish(operation["id"], "succeeded", detail)
                self.publish(operation["router"])
            elif now - since > timedelta(minutes=10):
                self.store.finish(
                    operation["id"], "unconfirmed", "Retorno não confirmado em dez minutos; sem repetição."
                )
                self.publish(operation["router"])

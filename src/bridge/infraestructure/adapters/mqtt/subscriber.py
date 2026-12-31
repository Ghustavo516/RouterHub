import hashlib
import hmac
import json
import os
import queue
import re
import time

from bridge.domain.execeptions.router_error import RouterError


class MqttSubscriber:
    """Queue commands outside the MQTT thread. Retained and duplicate deliveries cannot mutate routers."""

    def __init__(
        self, repository, control_router, gateway, publisher, client, tracker=None, scheduler=None, diagnostics=None
    ):
        self.repository = repository
        self.control_router = control_router
        self.gateway = gateway
        self.publisher = publisher
        self.client = client
        self.tracker = tracker
        self.scheduler = scheduler
        self.diagnostics = diagnostics
        self.pending = queue.Queue(maxsize=32)
        self.last_refresh = {}
        self.seen = {}
        self.migrations = queue.Queue(maxsize=1024)

    def on_message(self, client, userdata, message):
        if len(message.payload) > 8192:
            return

        if re.fullmatch(r"bridge/[a-f0-9]+/device/[a-f0-9]{12}", message.topic):
            if message.retain and message.payload:
                try:
                    self.migrations.put_nowait((message.topic, ""))
                except queue.Full:
                    pass
            return

        if message.topic.startswith("homeassistant/"):
            try:
                if self._obsolete_client_config(message.topic, message.payload):
                    self.migrations.put_nowait((message.topic, ""))
            except (ValueError, TypeError, KeyError, queue.Full):
                pass
            return

        if message.retain or message.dup:
            return
        try:
            self.pending.put_nowait((message.topic, bytes(message.payload)))
        except queue.Full:
            return

    def process_pending(self):
        for _ in range(30):
            try:
                topic, payload = self.migrations.get_nowait()
            except queue.Empty:
                break
            self.client.publish(topic, payload)

        for _ in range(10):
            try:
                topic, payload = self.pending.get_nowait()
            except queue.Empty:
                return
            router = None
            request_id = None
            try:
                parts = topic.split("/")
                if len(parts) != 3 or parts[0] != "bridge" or parts[2] != "command":
                    continue
                router = next((r for r in self.repository.list_all() if r.id.encode().hex() == parts[1]), None)
                if router is None:
                    continue
                command = json.loads(payload)
                if not isinstance(command, dict) or not isinstance(command.get("action"), str):
                    raise ValueError("Comando inválido.")
                request_id = command.get("nonce")
                if command["action"] in {"create_schedule", "cancel_schedule", "diagnostics", "reboot_all"} or (
                    command["action"] == "reboot" and self.scheduler is not None
                ):
                    if not self._authorized(command):
                        raise ValueError("Sessão administrativa não autorizada.")
                    parameters = command.get("parameters", {})
                    if not isinstance(parameters, dict):
                        raise ValueError("Parâmetros inválidos.")
                    if command["action"] == "reboot":
                        if set(parameters) != {"confirmation"}:
                            raise ValueError("Confirmação inválida.")
                        data = self.scheduler.reboot_one(router.id, parameters["confirmation"])
                    elif command["action"] == "reboot_all":
                        if self.scheduler is None or set(parameters) != {"confirmation"}:
                            raise ValueError("Confirmação inválida.")
                        data = self.scheduler.reboot_all(parameters["confirmation"])
                    elif command["action"] == "diagnostics":
                        if self.diagnostics is None or set(parameters) not in ({"kind"}, {"kind", "name"}):
                            raise ValueError("Diagnóstico indisponível.")
                        data = self.diagnostics.execute(router, **parameters)
                    elif command["action"] == "create_schedule":
                        if self.scheduler is None or set(parameters) != {"action", "parameters", "execute_at"}:
                            raise ValueError("Agendamento inválido.")
                        data = {"id": self.scheduler.create(router.id, **parameters)}
                    else:
                        if self.scheduler is None or set(parameters) != {"id"}:
                            raise ValueError("Cancelamento inválido.")
                        self.scheduler.cancel(router.id, parameters["id"])
                        data = {"cancelled": True}
                    self.client.publish(
                        f"bridge/{parts[1]}/result",
                        json.dumps({"success": True, "request_id": request_id, "data": data}),
                        retain=False,
                    )
                    continue
                if command["action"] == "approve_device":
                    if not self._authorized(command) or self.tracker is None:
                        raise ValueError("Sessão administrativa não autorizada.")
                    parameters = command.get("parameters")
                    if not isinstance(parameters, dict) or set(parameters) != {"mac", "approved"}:
                        raise ValueError("Parâmetros de aprovação inválidos.")
                    self.tracker.approve(router.id, parameters["mac"], parameters["approved"])
                    self.publisher.publish_history(router)
                    self.client.publish(
                        f"bridge/{parts[1]}/result",
                        json.dumps({"success": True, "request_id": request_id}),
                        retain=False,
                    )
                    continue
                if router.model in os.environ.get("BRIDGE_SUSPEND_MODELS", "").split(","):
                    raise ValueError("Autenticação suspensa até o roteador reconectar após reinicialização.")
                if command["action"] != "refresh" and not self._authorized(command):
                    raise ValueError("Sessão administrativa não autorizada.")
                if command["action"] == "read_settings":
                    if command.get("parameters", {}) != {}:
                        raise ValueError("Parâmetros inválidos.")
                    data = self.control_router.gateway.read_settings(router)
                    self.client.publish(
                        f"bridge/{parts[1]}/result",
                        json.dumps({"success": True, "request_id": request_id, "data": data}),
                        retain=False,
                    )
                    continue
                if command["action"] == "refresh":
                    now = time.monotonic()
                    if now - self.last_refresh.get(router.id, -100) < 10:
                        continue
                    self.last_refresh[router.id] = now
                else:
                    try:
                        result = self.control_router.execute(
                            router.id, command["action"], command.get("parameters", {})
                        )
                    except (RouterError, ValueError, TypeError, KeyError):
                        if self.tracker is not None:
                            self.tracker.audit(router.id, command["action"][:64], False)
                            self.publisher.publish_history(router)
                        raise
                    if self.tracker is not None:
                        self.tracker.audit(router.id, command["action"][:64], True)
                        self.publisher.publish_history(router)
                    if isinstance(result, dict) and result.get("accepted") is True:
                        self.client.publish(
                            f"bridge/{parts[1]}/result",
                            json.dumps({"success": True, "request_id": request_id, "data": result}),
                            retain=False,
                        )
                        continue
                metric, devices = self.gateway.collect(router)
                self.publisher.publish(router, metric, devices)
                self.client.publish(
                    f"bridge/{parts[1]}/result", json.dumps({"success": True, "request_id": request_id}), retain=False
                )
            except (RouterError, ValueError, TypeError, KeyError, UnicodeError):
                if router is not None:
                    self.client.publish(
                        f"bridge/{router.id.encode().hex()}/result",
                        json.dumps(
                            {
                                "success": False,
                                "request_id": request_id,
                                "error": "Controle desativado, parâmetros inválidos ou operação não confirmada.",
                            }
                        ),
                        retain=False,
                    )

    def _authorized(self, command):
        key = getattr(self.client, "control_key", None)
        if not isinstance(key, bytes):
            return False
        timestamp, nonce, signature = command.get("timestamp"), command.get("nonce"), command.get("signature")
        if type(timestamp) is not int or abs(time.time() - timestamp) > 60:
            return False
        if not isinstance(nonce, str) or not 16 <= len(nonce) <= 64 or not isinstance(signature, str):
            return False
        now = time.monotonic()
        self.seen = {value: created for value, created in self.seen.items() if now - created < 120}
        if nonce in self.seen or len(self.seen) >= 2048:
            return False
        body = {name: value for name, value in command.items() if name != "signature"}
        encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        expected = hmac.new(key, encoded, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return False
        self.seen[nonce] = now
        return True

    def _obsolete_client_config(self, topic, payload):
        if not payload:
            return False
        data = json.loads(payload)
        if not isinstance(data, dict):
            return False
        match = re.fullmatch(
            r"bridge_([a-f0-9]+)_([a-f0-9]{12})_(blocked|name|upload|download|reservation|remove_reservation)",
            data.get("unique_id", ""),
        )
        if not match:
            return False
        node, mac, kind = match.groups()
        if not any(router.id.encode().hex() == node for router in self.repository.list_all()):
            return False
        component = {
            "blocked": "switch",
            "name": "text",
            "upload": "number",
            "download": "number",
            "reservation": "text",
            "remove_reservation": "button",
        }[kind]
        expected_topic = f"homeassistant/{component}/bridge_{node}/{mac}_{kind}/config"
        return topic == expected_topic and data.get("unique_id") == f"bridge_{node}_{mac}_{kind}"

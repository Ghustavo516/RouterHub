import hashlib
import os
import threading

import paho.mqtt.client as mqtt


class MqttClient:
    """Dedicated Bridge connection; no router commands are subscribed."""

    def __init__(self):
        self._connected = threading.Event()
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="bridge-router-monitor")
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.will_set("bridge/availability", "offline", qos=1, retain=True)
        password = os.environ.get("BRIDGE_MQTT_PASSWORD", "")
        password_file = os.environ.get("BRIDGE_MQTT_PASSWORD_FILE")

        if password_file:
            from pathlib import Path

            password = Path(password_file).read_text().strip()
        if not password:
            raise ValueError("Configure a senha do broker exclusivo do Bridge.")
        self.control_key = hashlib.sha256(("bridge-control-v1\0" + password).encode()).digest()
        self._client.username_pw_set(os.environ.get("BRIDGE_MQTT_USERNAME", "bridge"), password)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.publish("bridge/availability", "online", qos=1, retain=True)
            client.subscribe([("bridge/+/command", 1), ("bridge/+/device/+", 1), ("homeassistant/+/+/+/config", 1)])
            self._connected.set()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self._connected.clear()

    def connect(self):
        self._client.connect(
            os.environ.get("BRIDGE_MQTT_HOST", "localhost"),
            int(os.environ.get("BRIDGE_MQTT_PORT", "1884")),
            keepalive=30,
        )
        self._client.loop_start()
        if not self._connected.wait(10):
            self.close()
            raise ConnectionError("O broker Bridge não confirmou a conexão.")

    def set_command_handler(self, handler):
        self._client.on_message = handler

    def publish(self, topic, payload, retain=True):
        if not self._connected.is_set():
            raise ConnectionError("Broker Bridge desconectado.")
        result = self._client.publish(topic, payload, qos=1, retain=retain)
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            raise ConnectionError("Publicação MQTT não confirmada.")

    def close(self):
        try:
            if self._connected.is_set():
                self.publish("bridge/availability", "offline")
        finally:
            self._client.disconnect()
            self._client.loop_stop()

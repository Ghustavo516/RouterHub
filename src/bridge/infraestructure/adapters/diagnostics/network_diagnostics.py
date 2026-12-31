"""Bounded diagnostics of the configured router, without arbitrary command execution."""

import re
import shutil
import socket
import statistics
import subprocess
import time
from ipaddress import ip_address

from bridge.domain.execeptions.router_error import RouterCapabilityError


class LocalNetworkDiagnostics:
    def execute(self, router, kind, name=None):
        if name is not None and kind != "dns":
            raise ValueError("O destino de ping e traceroute deve ser o roteador cadastrado.")
        if kind == "tcp":
            samples = []
            for _ in range(4):
                started = time.monotonic()
                try:
                    with socket.create_connection((router.host, router.port), timeout=1):
                        samples.append(round((time.monotonic() - started) * 1000, 2))
                except OSError:
                    samples.append(None)
            values = [value for value in samples if value is not None]
            return {
                "kind": "tcp",
                "samples_ms": samples,
                "average_ms": round(statistics.mean(values), 2) if values else None,
                "variation_ms": round(max(values) - min(values), 2) if values else None,
                "failed_percent": (4 - len(values)) * 25,
                "scope": "TCP à porta administrativa; não mede perda ICMP nem qualidade da Internet.",
            }
        if kind not in {"ping", "traceroute", "dns"}:
            raise ValueError("Diagnóstico inválido.")
        # Target comes from the private router repository, never from user-supplied shell text.
        target = name if name is not None else router.host
        if not isinstance(target, str):
            raise ValueError("Destino de diagnóstico inválido.")
        version = None
        try:
            version = ip_address(target).version
        except ValueError:
            if len(target) > 253 or not all(
                re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                for label in target.rstrip(".").split(".")
            ):
                raise ValueError("Destino de diagnóstico inválido.") from None
        binaries = {"ping": "ping", "traceroute": "traceroute", "dns": "getent"}
        binary = shutil.which(binaries[kind])
        if binary is None:
            raise RouterCapabilityError("Ferramenta de diagnóstico não instalada no servidor Bridge.")
        arguments = {
            "ping": [*(["-6"] if version == 6 else []), "-n", "-c", "4", "-W", "1", target],
            "traceroute": [*(["-6"] if version == 6 else []), "-n", "-m", "10", "-w", "1", "-q", "1", target],
            "dns": ["ahosts", target],
        }
        try:
            completed = subprocess.run(
                [binary, *arguments[kind]],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
                env={"PATH": "/usr/bin:/bin", "LANG": "C"},
            )
        except subprocess.TimeoutExpired:
            return {"kind": kind, "completed": False, "output": "O diagnóstico excedeu o limite de 12 segundos."}
        return {
            "kind": kind,
            "completed": completed.returncode == 0,
            "output": (completed.stdout + completed.stderr)[:8000],
        }

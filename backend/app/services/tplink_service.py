"""TP-Link service: selects protocol adapters under a shared brand API.

The current adapter handles the encrypted LuCI firmware found on Archer C60.
"""

from app.services import tplink_luci


def connect(host: str, username: str, password: str) -> dict:
    return tplink_luci.read_telemetry(host, username, password)


def set_guest(host: str, username: str, password: str, enabled: bool) -> dict:
    return tplink_luci.set_guest(host, username, password, enabled)

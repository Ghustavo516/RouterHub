"""Local history of clients observed during successful router reads."""

import sqlite3

from app.core.config import DATABASE_FILE


def save_snapshot(router_id: str, devices: list[dict]) -> None:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("UPDATE device_inventory SET active = 0 WHERE router_id = ?", (router_id,))
        for device in devices:
            mac = device.get("mac", "").strip().upper()
            if not mac:
                continue
            connection.execute(
                """INSERT INTO device_inventory (router_id, mac, name, ip, medium, active)
                   VALUES (?, ?, ?, ?, ?, 1)
                   ON CONFLICT(router_id, mac) DO UPDATE SET
                     name = excluded.name, ip = excluded.ip, medium = excluded.medium,
                     active = 1, last_seen = CURRENT_TIMESTAMP""",
                (router_id, mac[:32], device.get("name", "Dispositivo")[:100],
                 device.get("ip", "")[:64], device.get("medium", "")[:40]),
            )


def list_inventory() -> list[dict]:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT d.router_id AS routerId, d.mac, d.name, d.ip, d.medium,
                      d.active, d.first_seen AS firstSeen, d.last_seen AS lastSeen
               FROM device_inventory d JOIN routers r ON r.id = d.router_id
               ORDER BY d.active DESC, d.last_seen DESC, d.name"""
        ).fetchall()
    return [{**dict(row), "active": bool(row["active"])} for row in rows]


def rename_inventory_device(router_id: str, mac: str, name: str) -> None:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute(
            "UPDATE device_inventory SET name = ? WHERE router_id = ? AND mac = ?",
            (name, router_id, mac.upper()),
        )

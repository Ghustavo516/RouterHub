from __future__ import annotations

import os
import sqlite3
import uuid
import json
from datetime import datetime, timezone

from cryptography.fernet import Fernet

from app.core.config import DATA_DIR, DATABASE_FILE, KEY_FILE
from app.schemas.router import RouterCreate, RouterPublic, RouterUpdate
from app.services.central_user_store import initialize_users


def initialize_storage() -> None:
    DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(DATA_DIR, 0o700)
    if not KEY_FILE.exists():
        with KEY_FILE.open("xb") as key:
            os.chmod(KEY_FILE, 0o600)
            key.write(Fernet.generate_key())
    Fernet(KEY_FILE.read_bytes())
    with sqlite3.connect(DATABASE_FILE) as connection:
        initialize_users(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS routers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                host TEXT NOT NULL UNIQUE,
                username TEXT NOT NULL,
                password_encrypted BLOB NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS device_inventory (
                router_id TEXT NOT NULL,
                mac TEXT NOT NULL,
                name TEXT NOT NULL,
                ip TEXT NOT NULL,
                medium TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 0,
                first_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (router_id, mac)
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS router_snapshots (
                router_id TEXT PRIMARY KEY,
                telemetry_json TEXT NOT NULL,
                read_at TEXT NOT NULL
            )"""
        )
    os.chmod(DATABASE_FILE, 0o600)


def list_routers() -> list[RouterPublic]:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT r.id, r.name, r.brand, r.model, r.host, r.username, r.role,
                      s.telemetry_json, s.read_at
               FROM routers r LEFT JOIN router_snapshots s ON s.router_id = r.id
               ORDER BY r.created_at, r.name"""
        ).fetchall()
    return [_public_router(row) for row in rows]


def _public_router(row: sqlite3.Row) -> RouterPublic:
    data = {key: row[key] for key in ("id", "name", "brand", "model", "host", "username", "role")}
    if row["telemetry_json"]:
        snapshot = json.loads(row["telemetry_json"])
        data.update(
            snapshot=snapshot,
            lastReadAt=row["read_at"],
            clients=snapshot.get("clients"),
            cpu=snapshot.get("cpu"),
            memory=snapshot.get("memory"),
            uptime=snapshot.get("uptime", "—"),
            wanIp=snapshot.get("wanIp", "—"),
            guestEnabled=snapshot.get("guestEnabled", False),
            wifiNetworks=snapshot.get("wifiNetworks", []),
            capabilities=snapshot.get("capabilities", ["Leitura de clientes", "Leitura de Wi-Fi", "Leitura de WAN", "Leitura de reservas de IP"]),
        )
    return RouterPublic(**data)


def save_router_snapshot(router_id: str, telemetry: dict) -> None:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute(
            """INSERT INTO router_snapshots (router_id, telemetry_json, read_at)
               VALUES (?, ?, ?)
               ON CONFLICT(router_id) DO UPDATE SET
                 telemetry_json = excluded.telemetry_json, read_at = excluded.read_at""",
            (router_id, json.dumps(telemetry, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
        )


def create_router(data: RouterCreate) -> RouterPublic:
    cipher = Fernet(KEY_FILE.read_bytes())
    router_id = str(uuid.uuid4())
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute(
            "INSERT INTO routers (id, name, brand, model, host, username, password_encrypted, role) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (router_id, data.name.strip(), data.brand.strip(), data.model.strip(), data.host,
             data.username.strip(), cipher.encrypt(data.password.encode()), data.role.strip()),
        )
    return RouterPublic(
        id=router_id, name=data.name.strip(), brand=data.brand.strip(),
        model=data.model.strip(), host=data.host, username=data.username.strip(), role=data.role.strip()
    )


def get_router(router_id: str) -> RouterPublic | None:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """SELECT r.id, r.name, r.brand, r.model, r.host, r.username, r.role,
                      s.telemetry_json, s.read_at
               FROM routers r LEFT JOIN router_snapshots s ON s.router_id = r.id
               WHERE r.id = ?""", (router_id,)
        ).fetchone()
    return _public_router(row) if row else None


def get_router_credentials(router_id: str) -> tuple[RouterPublic, str] | None:
    """Return a router and its decrypted password for server-side connectors only."""
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT id, name, brand, model, host, username, role, password_encrypted FROM routers WHERE id = ?",
            (router_id,),
        ).fetchone()
    if row is None:
        return None
    public = {key: row[key] for key in ("id", "name", "brand", "model", "host", "username", "role")}
    password = Fernet(KEY_FILE.read_bytes()).decrypt(row["password_encrypted"]).decode()
    return RouterPublic(**public), password


def update_router(router_id: str, data: RouterUpdate) -> RouterPublic | None:
    with sqlite3.connect(DATABASE_FILE) as connection:
        row = connection.execute("SELECT host, brand, model, username FROM routers WHERE id = ?", (router_id,)).fetchone()
        if row is None:
            return None
        if data.password or (row[0], row[1], row[2], row[3]) != (data.host, data.brand.strip(), data.model.strip(), data.username.strip()):
            connection.execute("DELETE FROM router_snapshots WHERE router_id = ?", (router_id,))
        if data.password:
            cipher = Fernet(KEY_FILE.read_bytes())
            connection.execute(
                """UPDATE routers SET name = ?, brand = ?, model = ?, host = ?, username = ?,
                   password_encrypted = ?, role = ? WHERE id = ?""",
                (data.name.strip(), data.brand.strip(), data.model.strip(), data.host,
                 data.username.strip(), cipher.encrypt(data.password.encode()), data.role.strip(), router_id),
            )
        else:
            connection.execute(
                """UPDATE routers SET name = ?, brand = ?, model = ?, host = ?, username = ?,
                   role = ? WHERE id = ?""",
                (data.name.strip(), data.brand.strip(), data.model.strip(), data.host,
                 data.username.strip(), data.role.strip(), router_id),
            )
    return get_router(router_id)


def delete_router(router_id: str) -> bool:
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("DELETE FROM device_inventory WHERE router_id = ?", (router_id,))
        connection.execute("DELETE FROM router_snapshots WHERE router_id = ?", (router_id,))
        result = connection.execute("DELETE FROM routers WHERE id = ?", (router_id,))
    return result.rowcount > 0

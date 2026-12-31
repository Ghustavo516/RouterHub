"""Bounded local history. Only observations and sanitized action names are persisted."""

import json
import sqlite3
from pathlib import Path


class SqliteHistoryStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(
            "CREATE TABLE IF NOT EXISTS snapshots (router TEXT PRIMARY KEY, payload TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, router TEXT NOT NULL, payload TEXT NOT NULL);"
            "CREATE INDEX IF NOT EXISTS events_router ON events(router, id);"
        )
        path.chmod(0o600)

    def load(self, router_id):
        row = self.connection.execute("SELECT payload FROM snapshots WHERE router=?", (router_id,)).fetchone()
        return json.loads(row[0]) if row else {}

    def save(self, router_id, state, events):
        with self.connection:
            self.connection.execute(
                "INSERT INTO snapshots VALUES (?,?) ON CONFLICT(router) DO UPDATE SET payload=excluded.payload",
                (router_id, json.dumps(state)),
            )
            self.connection.executemany(
                "INSERT INTO events(router,payload) VALUES (?,?)", [(router_id, json.dumps(event)) for event in events]
            )
            self.connection.execute(
                "DELETE FROM events WHERE router=? AND id NOT IN "
                "(SELECT id FROM events WHERE router=? ORDER BY id DESC LIMIT 500)",
                (router_id, router_id),
            )

    def events(self, router_id, limit=100):
        rows = self.connection.execute(
            "SELECT id,payload FROM events WHERE router=? ORDER BY id DESC LIMIT ?", (router_id, min(limit, 500))
        )
        return [dict(json.loads(payload), id=identifier) for identifier, payload in rows]

    def close(self):
        self.connection.close()

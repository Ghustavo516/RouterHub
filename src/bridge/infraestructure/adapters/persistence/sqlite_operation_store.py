"""Durable, at-most-once scheduling. Interrupted operations are never silently retried."""

import json
import secrets


class SqliteOperationStore:
    def __init__(self, connection):
        self.connection = connection
        connection.execute(
            "CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, router TEXT NOT NULL, action TEXT NOT NULL, "
            "parameters TEXT NOT NULL, execute_at TEXT NOT NULL, status TEXT NOT NULL, detail TEXT)"
        )
        with connection:
            connection.execute("UPDATE operations SET status='interrupted' WHERE status='running'")

    def create(self, router_id, action, parameters, execute_at):
        identifier = secrets.token_hex(16)
        with self.connection:
            count = self.connection.execute("SELECT count(*) FROM operations WHERE status='pending'").fetchone()[0]
            if count >= 100:
                raise ValueError("Limite de 100 operações pendentes atingido.")
            self.connection.execute(
                "INSERT INTO operations VALUES (?,?,?,?,?,'pending',NULL)",
                (identifier, router_id, action, json.dumps(parameters), execute_at),
            )
        return identifier

    def create_batch(self, operations):
        identifiers = [secrets.token_hex(16) for _ in operations]
        with self.connection:
            count = self.connection.execute("SELECT count(*) FROM operations WHERE status='pending'").fetchone()[0]
            if count + len(operations) > 100:
                raise ValueError("O grupo excede o limite de operações pendentes.")
            for identifier, (router_id, action, parameters, execute_at) in zip(identifiers, operations, strict=True):
                self.connection.execute(
                    "INSERT INTO operations VALUES (?,?,?,?,?,'pending',NULL)",
                    (identifier, router_id, action, json.dumps(parameters), execute_at),
                )
        return identifiers

    def awaiting_reboot(self):
        rows = self.connection.execute(
            "SELECT id,router,execute_at FROM operations WHERE action='reboot' AND status='accepted'"
        )
        return [dict(id=row[0], router=row[1], execute_at=row[2]) for row in rows]

    def active_reboot(self, router_id):
        row = self.connection.execute(
            "SELECT id FROM operations WHERE router=? AND action='reboot' "
            "AND status IN ('pending','running','accepted')",
            (router_id,),
        ).fetchone()
        return row[0] if row else None

    def cancel(self, router_id, identifier):
        with self.connection:
            changed = self.connection.execute(
                "UPDATE operations SET status='cancelled' WHERE id=? AND router=? AND status='pending'",
                (identifier, router_id),
            ).rowcount
        if not changed:
            raise ValueError("Operação não encontrada ou já iniciada.")

    def list(self, router_id):
        rows = self.connection.execute(
            "SELECT id,action,parameters,execute_at,status,detail FROM operations WHERE router=? "
            "ORDER BY execute_at DESC LIMIT 100",
            (router_id,),
        )
        return [
            dict(
                id=row[0], action=row[1], parameters=json.loads(row[2]), execute_at=row[3], status=row[4], detail=row[5]
            )
            for row in rows
        ]

    def due(self, now):
        with self.connection:
            rows = self.connection.execute(
                "SELECT id,router,action,parameters,execute_at FROM operations "
                "WHERE status='pending' AND execute_at<=? ORDER BY execute_at LIMIT 10",
                (now,),
            ).fetchall()
            result = []
            for identifier, router_id, action, parameters, execute_at in rows:
                changed = self.connection.execute(
                    "UPDATE operations SET status='running' WHERE id=? AND status='pending'",
                    (identifier,),
                ).rowcount
                if changed:
                    result.append(
                        dict(
                            id=identifier,
                            router=router_id,
                            action=action,
                            parameters=json.loads(parameters),
                            execute_at=execute_at,
                        )
                    )
            return result

    def finish(self, identifier, status, detail):
        with self.connection:
            self.connection.execute("UPDATE operations SET status=?,detail=? WHERE id=?", (status, detail, identifier))
            self.connection.execute(
                "DELETE FROM operations WHERE status NOT IN ('pending','running') AND id NOT IN "
                "(SELECT id FROM operations ORDER BY execute_at DESC LIMIT 1000)"
            )

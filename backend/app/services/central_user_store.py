import hashlib
import hmac
import os
import sqlite3

from app.core.config import DATABASE_FILE


ITERATIONS = 390_000


def initialize_users(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS central_users (
            username TEXT PRIMARY KEY,
            password_salt BLOB NOT NULL,
            password_hash BLOB NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )


def has_user() -> bool:
    with sqlite3.connect(DATABASE_FILE) as connection:
        return connection.execute("SELECT EXISTS(SELECT 1 FROM central_users)").fetchone()[0] == 1


def create_first_user(username: str, password: str) -> bool:
    salt = os.urandom(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT EXISTS(SELECT 1 FROM central_users)").fetchone()[0]:
            return False
        connection.execute(
            "INSERT INTO central_users (username, password_salt, password_hash) VALUES (?, ?, ?)",
            (username, salt, password_hash),
        )
    return True


def valid_credentials(username: str, password: str) -> bool:
    with sqlite3.connect(DATABASE_FILE) as connection:
        row = connection.execute(
            "SELECT password_salt, password_hash FROM central_users WHERE username = ?", (username,)
        ).fetchone()
    if row is None:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), row[0], ITERATIONS)
    return hmac.compare_digest(candidate, row[1])

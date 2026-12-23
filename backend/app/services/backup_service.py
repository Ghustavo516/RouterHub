from __future__ import annotations

import base64
import json
import os
import sqlite3
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config import DATABASE_FILE, KEY_FILE
from app.schemas.router import RouterCreate


ITERATIONS = 390_000


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(
        algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS
    ).derive(passphrase.encode())


def export_backup(passphrase: str) -> dict[str, str | int]:
    cipher = Fernet(KEY_FILE.read_bytes())
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, name, brand, model, host, username, password_encrypted, role FROM routers ORDER BY created_at"
        ).fetchall()
    routers = [
        {
            "id": row["id"], "name": row["name"], "brand": row["brand"], "model": row["model"],
            "host": row["host"], "username": row["username"],
            "password": cipher.decrypt(row["password_encrypted"]).decode(),
            "role": row["role"],
        }
        for row in rows
    ]
    salt = os.urandom(16)
    nonce = os.urandom(12)
    payload = json.dumps({"version": 1, "routers": routers}, ensure_ascii=False).encode()
    encrypted = AESGCM(_derive_key(passphrase, salt)).encrypt(nonce, payload, None)
    return {
        "format": "roteadorhub-backup",
        "version": 1,
        "iterations": ITERATIONS,
        "salt": base64.b64encode(salt).decode(),
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(encrypted).decode(),
    }


def import_backup(passphrase: str, archive: dict) -> int:
    if archive.get("format") != "roteadorhub-backup" or archive.get("version") != 1:
        raise ValueError("Formato de backup inválido.")
    iterations = archive.get("iterations")
    if not isinstance(iterations, int) or not 100_000 <= iterations <= 1_000_000:
        raise ValueError("Parâmetros de backup inválidos.")
    try:
        salt = base64.b64decode(archive["salt"], validate=True)
        nonce = base64.b64decode(archive["nonce"], validate=True)
        ciphertext = base64.b64decode(archive["ciphertext"], validate=True)
        if len(salt) != 16 or len(nonce) != 12 or len(ciphertext) > 5_000_000:
            raise ValueError()
        key = PBKDF2HMAC(
            algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations
        ).derive(passphrase.encode())
        payload = AESGCM(key).decrypt(nonce, ciphertext, None)
        data = json.loads(payload)
        if data.get("version") != 1 or not isinstance(data.get("routers"), list):
            raise ValueError()
        routers = [RouterCreate.model_validate(item) for item in data["routers"]]
        ids = [
            str(uuid.UUID(item["id"])) if isinstance(item.get("id"), str) else str(uuid.uuid4())
            for item in data["routers"]
        ]
        if len({router.host for router in routers}) != len(routers):
            raise ValueError()
        if len(set(ids)) != len(ids):
            raise ValueError()
    except (KeyError, TypeError, ValueError, InvalidTag, json.JSONDecodeError):
        raise ValueError("Senha incorreta ou arquivo de backup inválido.") from None
    cipher = Fernet(KEY_FILE.read_bytes())
    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("DELETE FROM device_inventory")
        connection.execute("DELETE FROM router_snapshots")
        connection.execute("DELETE FROM routers")
        connection.executemany(
            "INSERT INTO routers (id, name, brand, model, host, username, password_encrypted, role) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    router_id, router.name, router.brand, router.model, router.host,
                    router.username, cipher.encrypt(router.password.encode()), router.role
                )
                for router_id, router in zip(ids, routers)
            ],
        )
    return len(routers)

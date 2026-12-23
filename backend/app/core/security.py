import base64
import binascii
import hashlib
import hmac
import secrets
import time

from fastapi import Header, HTTPException, Request

from app.core.config import KEY_FILE
from app.services.central_user_store import has_user, valid_credentials


SESSION_COOKIE = "roteadorhub_session"
SESSION_AGE_SECONDS = 30 * 24 * 60 * 60


def _session_key() -> bytes:
    return hashlib.sha256(b"roteadorhub-session-v2:" + KEY_FILE.read_bytes()).digest()


def create_session() -> str:
    issued_at = str(int(time.time()))
    nonce = secrets.token_urlsafe(24)
    data = f"v2.{issued_at}.{nonce}"
    signature = hmac.new(_session_key(), data.encode(), hashlib.sha256).hexdigest()
    return f"{data}.{signature}"


def valid_session(token: str | None) -> bool:
    if not token:
        return False
    try:
        version, issued_at, nonce, signature = token.split(".")
        timestamp = int(issued_at)
        if version != "v2" or not nonce or not 0 <= time.time() - timestamp <= SESSION_AGE_SECONDS:
            return False
        data = f"{version}.{issued_at}.{nonce}"
        expected = hmac.new(_session_key(), data.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected) and has_user()
    except (ValueError, TypeError, OSError):
        return False


def require_admin(request: Request, authorization: str | None = Header(default=None)) -> None:
    if valid_session(request.cookies.get(SESSION_COOKIE)):
        return
    try:
        scheme, encoded = (authorization or "").split(" ", 1)
        if scheme.lower() != "basic":
            raise ValueError()
        username, password = base64.b64decode(encoded, validate=True).decode().split(":", 1)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        raise HTTPException(status_code=401, detail="Autenticação necessária.") from None
    if not valid_credentials(username, password):
        raise HTTPException(status_code=401, detail="Credenciais inválidas.")

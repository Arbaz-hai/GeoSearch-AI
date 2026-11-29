from __future__ import annotations

import hashlib
import hmac
import os
import time
import secrets
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

def _local_secret() -> str:
    from app.settings import load_settings
    settings = load_settings()
    configured = os.environ.get("GEOSEARCH_TOKEN_SECRET")
    if configured:
        return configured
    path = settings.index_dir / ".auth-key"
    try:
        with path.open("x", encoding="utf-8") as stream:
            value = secrets.token_urlsafe(48)
            stream.write(value)
            return value
    except FileExistsError:
        value = path.read_text(encoding="utf-8").strip()
        if not value:
            raise RuntimeError("The local authentication key is empty")
        return value


_SECRET = _local_secret()
_BEARER = HTTPBearer(auto_error=False)
_TOKEN_TTL = 86400


def create_token(user_id: str, username: str) -> str:
    """Create a signed local auth token (HMAC-SHA256). No external JWT library needed."""
    expiry = int(time.time()) + _TOKEN_TTL
    payload = f"{user_id}:{username}:{expiry}"
    sig = hmac.new(_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def verify_token(credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER)) -> dict[str, Any]:
    """FastAPI dependency — validates the bearer token. Raises 401 on failure."""
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    token = credentials.credentials
    try:
        parts = token.rsplit(":", 1)
        if len(parts) != 2:
            raise ValueError("malformed")
        payload, sig = parts
        expected = hmac.new(_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("invalid signature")
        user_id, username, expiry_str = payload.split(":", 2)
        if int(time.time()) > int(expiry_str):
            raise ValueError("expired")
        return {"user_id": user_id, "username": username}
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )


def optional_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER),
) -> dict[str, Any] | None:
    """FastAPI dependency — returns user info or None (for optional auth)."""
    if credentials is None:
        return None
    return verify_token(credentials)

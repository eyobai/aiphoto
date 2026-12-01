import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import DeviceToken, User

TOKEN_PREFIX = "dev_"
# Avoid a DB write on every request: refresh last_seen_at at most this often.
LAST_SEEN_RESOLUTION = timedelta(hours=1)


def new_device_token() -> tuple[str, str]:
    """Returns (token for the client, sha256 to store)."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return authorization[7:].strip()


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    token = _bearer(authorization)
    if not token.startswith(TOKEN_PREFIX):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")
    device = db.scalar(
        select(DeviceToken).where(
            DeviceToken.token_hash == hash_token(token), DeviceToken.revoked_at.is_(None)
        )
    )
    if device is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")
    user = device.user
    if user.is_blocked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "account blocked")
    now = datetime.now(UTC)
    if device.last_seen_at is None or now - device.last_seen_at > LAST_SEEN_RESOLUTION:
        device.last_seen_at = now
        db.commit()
    return user


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_token.get_secret_value()
    if not expected or not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin only")

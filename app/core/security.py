from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.config import get_settings
from app.models.user import UserRole


password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password with the configured recommended password hasher."""

    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a password against its stored hash."""

    return password_hash.verify(password, hashed_password)


def create_access_token(
    subject: int,
    role: UserRole,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed access token containing the account role."""

    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    claims: dict[str, Any] = {
        "sub": str(subject),
        "role": role.value,
        "type": "access",
        "iat": now,
        "exp": expires_at,
    }
    return jwt.encode(
        claims,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def create_registration_token(phone: str) -> str:
    """Create a short-lived signed token proving phone verification."""

    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims: dict[str, Any] = {
        "sub": phone,
        "type": "registration",
        "iat": now,
        "exp": now + timedelta(minutes=settings.registration_token_expire_minutes),
    }
    return jwt.encode(
        claims,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT using only the configured algorithm."""

    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "iat", "sub", "type"]},
    )


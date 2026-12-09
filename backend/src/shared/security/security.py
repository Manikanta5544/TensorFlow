"""
Password hashing and JWT issuance/verification.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from src.shared.config.settings import get_settings

settings = get_settings()


def hash_password(plain_password: str) -> str:
    # bcrypt only uses the first 72 bytes; the API schema rejects longer passwords
    # so nothing is silently truncated.
    return bcrypt.hashpw(plain_password.encode(), bcrypt.gensalt()).decode()


# A real bcrypt hash of a throw-away string. Verifying against it for unknown emails
# makes "no such user" cost the same as "wrong password", so response time does not
# reveal which emails are registered.
DUMMY_PASSWORD_HASH = "$2b$12$2GlsrO0ATdbbCkrxJJ5.IecVLfl8CELsaNF5s8h8ll8rRp9COOZAa"


def burn_password_check(plain_password: str) -> None:
    verify_password(plain_password, DUMMY_PASSWORD_HASH)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())
    except ValueError:  # over-long input or a malformed stored hash: never authenticate
        return False


def create_access_token(*, subject: str | uuid.UUID, role: str, token_version: int = 0) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "ver": token_version,
        "exp": expire,
        "iat": datetime.now(UTC),
        "type": "access",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


class TokenPayload:
    def __init__(self, sub: str, role: str, ver: int = 0):
        self.sub = sub
        self.role = role
        self.ver = ver


def decode_access_token(token: str) -> TokenPayload:
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "role"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    # Tokens issued before revocation support carry no "ver"; treat as version 0.
    return TokenPayload(sub=payload["sub"], role=payload["role"], ver=int(payload.get("ver", 0)))

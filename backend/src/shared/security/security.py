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


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())
    except ValueError:  # over-long input or a malformed stored hash: never authenticate
        return False


def create_access_token(*, subject: str | uuid.UUID, role: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "exp": expire,
        "iat": datetime.now(UTC),
        "type": "access",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


class TokenPayload:
    def __init__(self, sub: str, role: str):
        self.sub = sub
        self.role = role


def decode_access_token(token: str) -> TokenPayload:
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "role"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return TokenPayload(sub=payload["sub"], role=payload["role"])

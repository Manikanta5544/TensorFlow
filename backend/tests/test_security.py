import jwt
import pytest

from src.shared.config.settings import get_settings
from src.shared.security.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

# Produced by the passlib/bcrypt-4 stack this project used before; existing
# users (including the seeded demo accounts) must keep working after the swap.
LEGACY_PASSLIB_HASH = "$2b$12$JrQkpbOWUfYjEgx59qbq9e1bWdkweMI3blPTgDix2voH3wNzJzLMC"


def test_legacy_passlib_hash_still_verifies():
    assert verify_password("DemoPass123!", LEGACY_PASSLIB_HASH)
    assert not verify_password("wrong", LEGACY_PASSLIB_HASH)


def test_hash_roundtrip_and_malformed_hash_never_authenticates():
    h = hash_password("S3cure-pass")
    assert verify_password("S3cure-pass", h)
    assert not verify_password("S3cure-pass", "not-a-hash")
    assert not verify_password("x" * 100, h)  # over 72 bytes: refused, not truncated


def test_token_requires_exp_sub_and_role():
    s = get_settings()
    no_exp = jwt.encode({"sub": "u", "role": "candidate"}, s.JWT_SECRET_KEY, algorithm="HS256")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(no_exp)
    ok = create_access_token(subject="u", role="candidate")
    assert decode_access_token(ok).sub == "u"


def test_register_rejects_password_over_72_bytes(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "long@x.com", "password": "é" * 40, "full_name": "L", "role": "candidate"},
    )
    assert resp.status_code == 422

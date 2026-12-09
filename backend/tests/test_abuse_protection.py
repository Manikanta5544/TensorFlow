"""Rate limiting, lockout, revocation, quotas and password policy."""

import pytest

from src.shared.config.settings import get_settings

REG = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"


def _register(client, email, role="candidate", password="Sturdy-Pass-77", **extra):
    body = {"email": email, "password": password, "full_name": "Test User", "role": role, **extra}
    return client.post(REG, json=body)


def _tune(monkeypatch, **values):
    s = get_settings()
    for key, value in values.items():
        monkeypatch.setattr(s, key, value)


# ---- registration throttle
def test_registration_is_limited_per_ip_with_retry_after(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_REGISTER_PER_IP_PER_HOUR=3)
    codes = [_register(client, f"u{i}@example.com").status_code for i in range(5)]
    assert codes == [201, 201, 201, 429, 429]
    resp = _register(client, "u9@example.com")
    assert resp.status_code == 429
    assert int(resp.headers["retry-after"]) >= 1
    assert resp.json()["error"]["code"] == "RATE_LIMITED"


def test_forwarded_header_is_ignored_unless_proxy_is_trusted(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_REGISTER_PER_IP_PER_HOUR=1, TRUST_PROXY_HEADERS=False)
    assert _register(client, "a@example.com").status_code == 201
    spoofed = client.post(
        REG,
        json={
            "email": "b@example.com",
            "password": "Sturdy-Pass-77",
            "full_name": "B B",
            "role": "candidate",
        },
        headers={"X-Forwarded-For": "203.0.113.9"},
    )
    assert spoofed.status_code == 429  # spoofing the header does not buy a fresh quota


def test_trusted_proxy_header_separates_clients(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_REGISTER_PER_IP_PER_HOUR=1, TRUST_PROXY_HEADERS=True)

    def reg(email, ip):
        return client.post(
            REG,
            json={"email": email, "password": "Sturdy-Pass-77", "full_name": "T T", "role": "candidate"},
            headers={"X-Forwarded-For": ip},
        ).status_code

    assert reg("a@example.com", "198.51.100.1") == 201
    assert reg("b@example.com", "198.51.100.2") == 201
    assert reg("c@example.com", "198.51.100.1") == 429


def test_rate_limit_can_be_disabled(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_REGISTER_PER_IP_PER_HOUR=1, RATE_LIMIT_ENABLED=False)
    assert [_register(client, f"d{i}@example.com").status_code for i in range(3)] == [201, 201, 201]


# ---- login lockout
def test_repeated_failures_lock_out_even_the_right_password(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_LOGIN_FAILURES_PER_IP_EMAIL_PER_15MIN=3)
    assert _register(client, "victim@example.com").status_code == 201
    bad = {"email": "victim@example.com", "password": "wrong-password"}
    assert [client.post(LOGIN, json=bad).status_code for _ in range(3)] == [401, 401, 401]
    locked = client.post(LOGIN, json={"email": "victim@example.com", "password": "Sturdy-Pass-77"})
    assert locked.status_code == 429
    assert "retry-after" in locked.headers


def test_failures_for_unknown_emails_also_count(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_LOGIN_FAILURES_PER_IP_EMAIL_PER_15MIN=2)
    body = {"email": "ghost@example.com", "password": "whatever-123"}
    assert [client.post(LOGIN, json=body).status_code for _ in range(3)] == [401, 401, 429]


def test_unknown_email_still_runs_a_password_check(client, monkeypatch):
    calls = []
    import src.auth.application.service as svc

    monkeypatch.setattr(svc, "burn_password_check", lambda pw: calls.append(pw))
    client.post(LOGIN, json={"email": "nobody@example.com", "password": "whatever-123"})
    assert calls == ["whatever-123"]


def test_successful_login_unaffected_by_other_users_failures(client, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_LOGIN_FAILURES_PER_IP_EMAIL_PER_15MIN=2)
    _register(client, "good@example.com")
    for _ in range(3):
        client.post(LOGIN, json={"email": "other@example.com", "password": "nope-nope-1"})
    ok = client.post(LOGIN, json={"email": "good@example.com", "password": "Sturdy-Pass-77"})
    assert ok.status_code == 200


# ---- revocation
def test_logout_revokes_every_outstanding_token(client):
    _register(client, "rev@example.com")
    t1 = client.post(LOGIN, json={"email": "rev@example.com", "password": "Sturdy-Pass-77"}).json()["data"][
        "access_token"
    ]
    t2 = client.post(LOGIN, json={"email": "rev@example.com", "password": "Sturdy-Pass-77"}).json()["data"][
        "access_token"
    ]
    h1, h2 = {"Authorization": f"Bearer {t1}"}, {"Authorization": f"Bearer {t2}"}
    assert client.get("/api/v1/auth/me", headers=h1).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=h1).status_code == 204
    assert client.get("/api/v1/auth/me", headers=h1).status_code == 401
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 401
    fresh = client.post(LOGIN, json={"email": "rev@example.com", "password": "Sturdy-Pass-77"}).json()[
        "data"
    ]["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh}"}).status_code == 200


def test_logout_requires_authentication(client):
    assert client.post("/api/v1/auth/logout").status_code == 401


def test_token_without_version_claim_still_valid_for_version_zero(client):
    """Tokens issued before revocation shipped have no 'ver' claim."""
    import jwt

    _register(client, "legacy@example.com")
    me = client.post(LOGIN, json={"email": "legacy@example.com", "password": "Sturdy-Pass-77"}).json()["data"]
    s = get_settings()
    claims = jwt.decode(me["access_token"], s.JWT_SECRET_KEY, algorithms=["HS256"])
    claims.pop("ver")
    legacy = jwt.encode(claims, s.JWT_SECRET_KEY, algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {legacy}"}).status_code == 200


# ---- password policy
@pytest.mark.parametrize(
    "password",
    ["short1!", "password123", "aaaaaaaaaaaa", "1234567890", "x" * 80, "é" * 40],
)
def test_weak_passwords_are_rejected(client, password):
    assert _register(client, "weak@example.com", password=password).status_code == 422


def test_password_containing_email_name_is_rejected(client):
    assert _register(client, "jonathan@example.com", password="jonathan-2026!").status_code == 422


# ---- quotas
def test_recruiter_cannot_exceed_active_job_limit(client, recruiter_headers, monkeypatch):
    _tune(monkeypatch, MAX_ACTIVE_JOBS_PER_RECRUITER=2, RATE_LIMIT_ENABLED=False)
    job = {
        "title": "Engineer",
        "company_name": "Co",
        "location": "Remote",
        "description": "A sufficiently long description for validation.",
        "employment_type": "full_time",
        "experience_level": "mid",
    }
    ids = []
    for _ in range(2):
        r = client.post("/api/v1/jobs", json=job, headers=recruiter_headers)
        assert r.status_code == 201
        ids.append(r.json()["data"]["id"])
    over = client.post("/api/v1/jobs", json=job, headers=recruiter_headers)
    assert over.status_code == 409
    assert over.json()["error"]["code"] == "JOB_LIMIT_REACHED"
    assert client.delete(f"/api/v1/jobs/{ids[0]}", headers=recruiter_headers).status_code == 204
    assert client.post("/api/v1/jobs", json=job, headers=recruiter_headers).status_code == 201


def test_job_creation_is_rate_limited_per_user(client, recruiter_headers, monkeypatch):
    _tune(monkeypatch, RATE_LIMIT_JOBS_PER_USER_PER_HOUR=1)
    job = {
        "title": "Engineer",
        "company_name": "Co",
        "location": "Remote",
        "description": "A sufficiently long description for validation.",
        "employment_type": "full_time",
        "experience_level": "mid",
    }
    assert client.post("/api/v1/jobs", json=job, headers=recruiter_headers).status_code == 201
    assert client.post("/api/v1/jobs", json=job, headers=recruiter_headers).status_code == 429

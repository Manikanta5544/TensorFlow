def test_recruiter_can_generate_job_description(client, recruiter_headers):
    resp = client.post(
        "/api/v1/ai/job-description",
        json={
            "role_title": "Senior Backend Engineer",
            "experience_level": "senior",
            "key_skills": ["Python", "FastAPI", "PostgreSQL"],
        },
        headers=recruiter_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "generated_description" in body["data"]
    assert len(body["data"]["generated_description"]) > 0


def test_candidate_cannot_generate_job_description(client, candidate_headers):
    resp = client.post(
        "/api/v1/ai/job-description",
        json={"role_title": "Anything", "experience_level": "mid", "key_skills": ["Python"]},
        headers=candidate_headers,
    )
    assert resp.status_code == 403


def test_ai_request_is_audited(client, recruiter_headers, db_session):
    from src.ai.domain.entities import AIRequest

    client.post(
        "/api/v1/ai/job-description",
        json={"role_title": "QA Engineer", "experience_level": "mid", "key_skills": ["Selenium"]},
        headers=recruiter_headers,
    )
    audit_rows = db_session.query(AIRequest).all()
    assert len(audit_rows) == 1
    assert audit_rows[0].succeeded is True
    assert audit_rows[0].provider == "mock"


def _generate(client, headers):
    return client.post(
        "/api/v1/ai/job-description",
        json={"role_title": "QA Engineer", "experience_level": "mid", "key_skills": ["Selenium"]},
        headers=headers,
    )


def test_per_user_daily_limit(client, recruiter_headers, monkeypatch):
    from src.shared.config.settings import get_settings

    monkeypatch.setattr(get_settings(), "AI_DAILY_LIMIT_PER_USER", 2)
    assert _generate(client, recruiter_headers).status_code == 200
    assert _generate(client, recruiter_headers).status_code == 200
    resp = _generate(client, recruiter_headers)
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "RATE_LIMITED"


def test_global_daily_limit(client, recruiter_headers, monkeypatch):
    from src.shared.config.settings import get_settings

    monkeypatch.setattr(get_settings(), "AI_DAILY_LIMIT_GLOBAL", 1)
    assert _generate(client, recruiter_headers).status_code == 200
    assert _generate(client, recruiter_headers).status_code == 429


def test_provider_failure_is_502_and_never_leaks_upstream_body(client, recruiter_headers, monkeypatch):
    import httpx

    from src.ai.infrastructure import providers

    def fake_post(*_a, **_k):
        req = httpx.Request("POST", "https://api.groq.example/openai/v1/chat/completions")
        return httpx.Response(401, request=req, json={"error": "Invalid API Key sk-leaky-secret"})

    monkeypatch.setattr(providers.httpx, "post", fake_post)
    monkeypatch.setattr(
        "src.ai.application.service.get_llm_provider",
        lambda: providers.OpenAICompatibleProvider(
            api_key="k", base_url="https://api.groq.example/openai/v1", model="m"
        ),
    )
    resp = client.post(
        "/api/v1/ai/job-description",
        json={"role_title": "QA Engineer", "experience_level": "mid", "key_skills": ["Python"]},
        headers=recruiter_headers,
    )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "AI_PROVIDER_ERROR"
    assert "sk-leaky-secret" not in resp.text

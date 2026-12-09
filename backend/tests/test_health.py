def test_health_check(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_readiness_check(client):
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"


def test_request_id_header_is_echoed(client):
    resp = client.get("/health", headers={"X-Request-ID": "test-correlation-id-123"})
    assert resp.headers["x-request-id"] == "test-correlation-id-123"


def test_unknown_route_returns_404(client):
    resp = client.get("/api/v1/nonexistent")
    assert resp.status_code == 404


def test_unsafe_request_id_is_replaced(client):
    resp = client.get("/health", headers={"X-Request-ID": "x" * 500})
    assert 0 < len(resp.headers["x-request-id"]) <= 64
    resp = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert resp.headers["x-request-id"] == "trace-123"


def test_security_headers_present(client):
    resp = client.get("/health")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["referrer-policy"] == "no-referrer"


def test_database_data_error_is_422_not_500(client, monkeypatch):
    from sqlalchemy.exc import DataError

    from src.jobs.application.service import JobService

    def boom(*_args, **_kwargs):
        raise DataError("stmt", {}, Exception("PostgreSQL text fields cannot contain NUL (0x00) bytes"))

    monkeypatch.setattr(JobService, "list_jobs", boom)
    resp = client.get("/api/v1/jobs", params={"search": "x"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_root_returns_index_not_404(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["health"] == "/health"

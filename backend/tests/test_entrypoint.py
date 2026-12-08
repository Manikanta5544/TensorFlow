import json
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
PROBE = """
import asyncio, json, os, sys
sys.path.insert(0, os.getcwd())
import index
sent = []
async def run():
    async def receive(): return {"type": "http.request"}
    async def send(m): sent.append(m)
    await index.app({"type": "http", "method": "GET", "path": "/health", "raw_path": b"/health", "query_string": b"", "headers": [], "scheme": "http", "server": ("t", 80), "client": ("c", 1), "http_version": "1.1", "root_path": ""}, receive, send)
asyncio.run(run())
print("RESULT " + json.dumps([sent[0]["status"], sent[1]["body"].decode()]))
"""


def _run(env_extra):
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("JWT_SECRET_KEY", "DATABASE_URL", "APP_ENV")}
    env.update(env_extra)
    out = subprocess.run(
        [sys.executable, "-c", PROBE], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60
    )
    return out


def _result(out):
    line = next(ln for ln in out.stdout.splitlines() if ln.startswith("RESULT "))
    return json.loads(line[len("RESULT ") :])


def test_bad_config_yields_safe_503_without_secret_values():
    secret = "super-secret-database-password-123"
    out = _run({"DATABASE_URL": f"postgresql://u:{secret}@h/db"})  # JWT_SECRET_KEY missing
    status, body = _result(out)
    assert status == 503
    assert "JWT_SECRET_KEY" in body.upper() or "jwt_secret_key" in body
    assert secret not in body and secret not in out.stderr


def test_good_config_loads_real_app():
    out = _run({"DATABASE_URL": "sqlite:///:memory:", "JWT_SECRET_KEY": "k" * 40, "APP_ENV": "test"})
    status, _ = _result(out)
    assert status != 503

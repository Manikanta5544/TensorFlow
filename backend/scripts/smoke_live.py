"""End-to-end smoke test against a deployed API (and optionally its frontend).

Stdlib only, so it runs anywhere:

    python -m scripts.smoke_live https://api.example.vercel.app https://app.example.vercel.app

Exits 1 if any check fails. Uses the seeded demo candidate account.
"""

import contextlib
import json
import sys
import time
import urllib.error
import urllib.request

DEMO_EMAIL = "candidate1@tensorflow.example.com"
DEMO_PASSWORD = "DemoPass123!"
results: list[bool] = []


def call(method, url, body=None, headers=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {}, str(e)


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    api = sys.argv[1].rstrip("/")
    frontend = sys.argv[2].rstrip("/") if len(sys.argv) > 2 else None

    t = time.time()
    s, _, b = call("GET", f"{api}/health", timeout=60)
    check("liveness /health", s == 200, f"{s} {b[:80]}")
    print(f"       first response in {time.time() - t:.1f}s")

    s, _, b = call("GET", f"{api}/ready")
    check("readiness /ready (database)", s == 200, f"{s} {b[:80]}")

    s, _, b = call("GET", f"{api}/api/v1/jobs?page_size=5")
    total = 0
    with contextlib.suppress(Exception):
        total = json.loads(b)["meta"]["total"]
    check("jobs list has seeded data", s == 200 and total >= 15, f"{s} total={total}")

    s, _, b = call("POST", f"{api}/api/v1/auth/login", {"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    token = None
    with contextlib.suppress(Exception):
        token = json.loads(b)["data"]["access_token"]
    check("demo login", s == 200 and bool(token), f"{s} {b[:80]}")

    if token:
        s, _, b = call("GET", f"{api}/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        check("auth/me with token", s == 200 and DEMO_EMAIL in b, f"{s}")
        s, _, _ = call("GET", f"{api}/api/v1/applications/mine", headers={"Authorization": f"Bearer {token}"})
        check("applications/mine with token", s == 200, f"{s}")

    s, _, _ = call("GET", f"{api}/api/v1/auth/me")
    check("auth/me without token is rejected", s in (401, 403), f"{s}")

    s, _, _ = call("POST", f"{api}/api/v1/jobs", {"title": "x"})
    check("anonymous job create is rejected", s in (401, 403), f"{s}")

    if frontend:
        s, h, _ = call(
            "OPTIONS",
            f"{api}/api/v1/jobs",
            headers={"Origin": frontend, "Access-Control-Request-Method": "GET"},
        )
        allow = {k.lower(): v for k, v in h.items()}.get("access-control-allow-origin")
        check("CORS allows the frontend origin", allow == frontend, f"{s} allow={allow}")

        s, h, _ = call(
            "OPTIONS",
            f"{api}/api/v1/jobs",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        allow = {k.lower(): v for k, v in h.items()}.get("access-control-allow-origin")
        check("CORS denies a foreign origin", allow != "https://evil.example", f"allow={allow}")

        s, _, _ = call("GET", frontend)
        check("frontend loads", s == 200, f"{s}")
        s, _, _ = call("GET", f"{frontend}/jobs")
        check("frontend deep link (SPA rewrite)", s == 200, f"{s}")

    failed = results.count(False)
    print(f"\n{results.count(True)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

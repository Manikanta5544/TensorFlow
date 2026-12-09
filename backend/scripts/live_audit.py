"""Live audit of a deployed TensorFlow API: functionality, security, latency,
throughput and availability. Stdlib only.

    python -m scripts.live_audit API_URL FRONTEND_URL [--write] [--ai] [--load N] [--workers W]

Read-only by default (security probes, latency, availability, throughput on
GET endpoints). ``--write`` also runs the end-to-end functional flow: it
creates two throw-away accounts (audit-*@tensorflow.example.com), one job and
one application, then deletes the job. ``--ai`` adds ONE call to the LLM
endpoint (uses your Groq quota). Throughput is deliberately modest
(default 200 requests); this is a portfolio app on a free plan, not a stress rig.

Exit code 1 if any check FAILs. WARN means "worth knowing", not a failure.
Test accounts remain afterwards; ``python -m seed.seed --reset --confirm`` cleans them.
"""

import argparse
import base64
import contextlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
results: list[tuple[str, str, str]] = []


def record(level, name, detail=""):
    results.append((level, name, detail))
    print(f"[{level}] {name}" + (f"  - {detail}" if detail else ""))


def check(name, ok, detail="", warn_only=False):
    record(PASS if ok else (WARN if warn_only else FAIL), name, "" if ok else detail)


def call(method, url, body=None, token=None, headers=None, timeout=30, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, h, text = r.status, dict(r.headers), r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        status, h, text = e.code, dict(e.headers), e.read().decode(errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        status, h, text = 0, {}, str(e)
    ms = (time.perf_counter() - t0) * 1000
    h = {k.lower(): v for k, v in h.items()}
    parsed = None
    with contextlib.suppress(Exception):
        parsed = json.loads(text)
    return status, h, parsed, text, ms


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))] if s else 0.0


# ----------------------------------------------------------------- availability / latency
def availability_and_latency(api, n=30):
    print("\n== Availability and latency (sequential, warm) ==")
    for path, p95_limit in (("/health", 1500), ("/api/v1/jobs?page_size=10", 2500), ("/ready", 3000)):
        times, ok = [], 0
        for _ in range(n):
            s, _, _, _, ms = call("GET", api + path)
            ok += s == 200
            times.append(ms)
        record(
            PASS if ok == n else FAIL,
            f"availability {path}",
            f"{ok}/{n} OK ({100 * ok / n:.1f}%)",
        )
        p50, p95, mx = pct(times, 50), pct(times, 95), max(times)
        check(
            f"latency {path}",
            p95 <= p95_limit,
            f"p50={p50:.0f}ms p95={p95:.0f}ms max={mx:.0f}ms (limit p95<={p95_limit}ms)",
            warn_only=True,
        )
        if p95 <= p95_limit:
            print(f"       p50={p50:.0f}ms p95={p95:.0f}ms max={mx:.0f}ms")


def throughput(api, total, workers):
    print(f"\n== Throughput ({total} requests per endpoint, {workers} concurrent) ==")
    for path in ("/health", "/api/v1/jobs?page_size=10"):
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as ex:
            out = list(ex.map(lambda _, p=path: call("GET", api + p, timeout=30), range(total)))
        wall = time.perf_counter() - t0
        statuses = [o[0] for o in out]
        ok = statuses.count(200)
        lat = [o[4] for o in out]
        rps = total / wall
        limited = statuses.count(429)
        check(
            f"throughput {path}",
            ok == total,
            f"{ok}/{total} OK, 429s={limited}, other errors={total - ok - limited}",
        )
        print(
            f"       {rps:.1f} req/s, p50={pct(lat, 50):.0f}ms p95={pct(lat, 95):.0f}ms max={max(lat):.0f}ms"
        )


# ----------------------------------------------------------------------------- security
def b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


def security(api, frontend):
    print("\n== Security ==")
    v1 = api + "/api/v1"
    s, h, _, text, _ = call("GET", api + "/health")
    check(
        "nosniff header", h.get("x-content-type-options") == "nosniff", "missing X-Content-Type-Options", True
    )
    check("HSTS header", "strict-transport-security" in h, "missing Strict-Transport-Security", True)
    check("no server version leak", "uvicorn" not in h.get("server", "").lower(), h.get("server", ""), True)

    # authentication
    s, *_ = call("GET", v1 + "/auth/me")
    check("no token rejected", s == 401, f"status {s}")
    s, *_ = call("GET", v1 + "/auth/me", token="not.a.jwt")
    check("garbage token rejected", s == 401, f"status {s}")
    none_tok = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': str(uuid.uuid4()), 'role': 'recruiter', 'type': 'access'})}."
    s, h_none, _, _, _ = call("GET", v1 + "/auth/me", token=none_tok)
    # 401 from the app, or 403 if the hosting platform's firewall drops the token first.
    check("alg=none token rejected", s in (401, 403), f"status {s}")
    if s == 403:
        print(f"       blocked before the app (x-vercel-mitigated={h_none.get('x-vercel-mitigated')!r})")
    forged = f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64({'sub': str(uuid.uuid4()), 'role': 'recruiter', 'type': 'access', 'exp': 4102444800})}.AAAA"
    s, *_ = call("POST", v1 + "/jobs", {"title": "x"}, token=forged)
    check("forged recruiter token rejected", s == 401, f"status {s}")

    # login hygiene
    s1, _, b1, _, _ = call(
        "POST", v1 + "/auth/login", {"email": "nobody-xyz@example.com", "password": "Wrong-pass-1"}
    )
    s2, _, b2, _, _ = call(
        "POST", v1 + "/auth/login", {"email": "candidate1@tensorflow.example.com", "password": "Wrong-pass-1"}
    )
    same = s1 == s2 == 401 and (b1 or {}).get("error", {}).get("message") == (b2 or {}).get("error", {}).get(
        "message"
    )
    check("login error identical for unknown user and wrong password", same, f"{s1} vs {s2}")
    # The limiter keys failures on (client IP, email), so hammer ONE address.
    target = f"ratelimit-probe-{uuid.uuid4().hex[:8]}@example.com"
    codes = [
        call("POST", v1 + "/auth/login", {"email": target, "password": "Wrong-pass-1"})[0] for i in range(8)
    ]
    check(
        "login brute force is throttled (8 bad logins, same email)",
        429 in codes,
        f"no 429 seen, codes={codes}: limiter inactive, or the client IP is not trusted behind the proxy",
    )

    # injection / input handling
    for payload in (
        "' OR '1'='1",
        "%' OR 1=1 --",
        "'; DROP TABLE jobs; --",
        "%",
        "_" * 50,
        "\u0000",
        "<script>alert(1)</script>",
    ):
        s, _, _, text, _ = call("GET", v1 + "/jobs?search=" + urllib.parse.quote(payload))
        check(
            f"search payload {payload[:20]!r} handled",
            s in (200, 422) and "Traceback" not in text,
            f"status {s}",
        )
    s, _, _, _, _ = call("GET", v1 + "/jobs?page_size=100000")
    check("page_size capped (422)", s == 422, f"status {s}")
    s, _, _, _, _ = call("GET", v1 + "/jobs?sort_by=hashed_password;--")
    check("unknown sort column harmless", s == 200, f"status {s}")
    s, _, body, text, _ = call("POST", v1 + "/auth/login", raw=b"{not json")
    check("malformed JSON -> 422 without stack trace", s == 422 and "Traceback" not in text, f"status {s}")
    s, *_ = call("GET", v1 + "/jobs/not-a-uuid")
    check("malformed id -> 422", s == 422, f"status {s}")
    s, *_ = call("GET", v1 + f"/jobs/{uuid.uuid4()}")
    check("unknown id -> 404", s == 404, f"status {s}")
    s, _, _, text, _ = call("GET", api + "/.env")
    check("/.env not served", s in (404, 405) and "JWT_SECRET" not in text, f"status {s}")
    s, h, _, _, _ = call("GET", v1 + "/jobs", headers={"X-Request-ID": "x" * 5000})
    echoed = h.get("x-request-id", "")
    check(
        "oversized X-Request-ID not echoed verbatim", len(echoed) < 200, f"echoed {len(echoed)} chars", True
    )

    # CORS
    for origin, expect in ((frontend, True), ("https://evil.example", False), ("null", False)):
        s, h, *_ = call(
            "OPTIONS", v1 + "/jobs", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        )
        allowed = h.get("access-control-allow-origin") in (origin, "*") and (
            h.get("access-control-allow-origin") == origin
        )
        check(
            f"CORS {'allows' if expect else 'denies'} {origin}",
            allowed == expect,
            f"allow={h.get('access-control-allow-origin')}",
        )
    s, h, *_ = call(
        "OPTIONS",
        v1 + "/jobs",
        headers={"Origin": frontend, "Access-Control-Request-Method": "GET"},
    )
    check(
        "CORS does not allow credentials (bearer auth needs none)",
        h.get("access-control-allow-credentials") != "true",
        "Access-Control-Allow-Credentials: true",
        warn_only=True,
    )

    # info exposure
    s, *_ = call("GET", api + "/api/docs")
    record(
        WARN if s == 200 else PASS,
        "API docs publicly reachable (/api/docs)",
        "fine for a portfolio; disable in a real product" if s == 200 else "",
    )


# --------------------------------------------------------------------------- functionality
def functionality(api, ai):
    print("\n== Functionality (end-to-end, writes test data) ==")
    v1 = api + "/api/v1"
    tag = uuid.uuid4().hex[:8]
    pw = "Audit-Pass-123!"
    rec_email, cand_email, rec2_email = (
        f"audit-{x}-{tag}@tensorflow.example.com" for x in ("rec", "cand", "rec2")
    )

    def reg(email, role, company=None):
        body = {"email": email, "password": pw, "full_name": "Audit Bot", "role": role}
        if company:
            body["company_name"] = company
        return call("POST", v1 + "/auth/register", body)

    s, _, b, _, _ = reg(rec_email, "recruiter", "Audit Co")
    check("register recruiter", s == 201, f"status {s}")
    rec_tok = ((b or {}).get("data") or {}).get("access_token")
    s, _, b, _, _ = reg(cand_email, "candidate")
    check("register candidate", s == 201, f"status {s}")
    cand_tok = ((b or {}).get("data") or {}).get("access_token")
    s, _, b, _, _ = reg(rec2_email, "recruiter", "Other Co")
    rec2_tok = ((b or {}).get("data") or {}).get("access_token")
    if not (rec_tok and cand_tok and rec2_tok):
        record(FAIL, "functional flow aborted", "registration failed")
        return
    s, *_ = reg(rec_email, "recruiter", "Audit Co")
    check("duplicate email -> 409", s == 409, f"status {s}")
    s, *_ = call(
        "POST",
        v1 + "/auth/register",
        {"email": "bad", "password": "x", "full_name": "A", "role": "candidate"},
    )
    check("invalid registration -> 422", s == 422, f"status {s}")
    s, *_ = call(
        "POST",
        v1 + "/auth/register",
        {"email": f"r-{tag}@x.com", "password": pw, "full_name": "No Co", "role": "recruiter"},
    )
    check("recruiter without company -> 422", s == 422, f"status {s}")
    s, _, b, _, _ = call("POST", v1 + "/auth/login", {"email": cand_email.upper(), "password": pw})
    check("login (case-insensitive email)", s == 200, f"status {s}")
    s, _, b, _, _ = call("GET", v1 + "/auth/me", token=cand_tok)
    check(
        "auth/me returns the caller",
        s == 200 and (b or {}).get("data", {}).get("email") == cand_email,
        f"status {s}",
    )
    check("password hash never returned", "hashed_password" not in json.dumps(b), "hash leaked")

    job = {
        "title": f"Audit Engineer {tag}",
        "company_name": "Audit Co",
        "location": "Hyderabad, India",
        "description": "A throw-away job created by the live audit script to test the API.",
        "requirements": "Python",
        "employment_type": "full_time",
        "experience_level": "mid",
        "salary_min": 100000,
        "salary_max": 200000,
    }
    s, *_ = call("POST", v1 + "/jobs", job, token=cand_tok)
    check("candidate cannot create job (403)", s == 403, f"status {s}")
    s, _, b, _, _ = call("POST", v1 + "/jobs", {**job, "salary_min": 9, "salary_max": 1}, token=rec_tok)
    check("salary_min > salary_max -> 422", s == 422, f"status {s}")
    s, _, b, _, _ = call("POST", v1 + "/jobs", job, token=rec_tok)
    job_id = ((b or {}).get("data") or {}).get("id")
    check("recruiter creates job", s == 201 and bool(job_id), f"status {s}")
    if not job_id:
        return
    s, _, b, _, _ = call("GET", v1 + f"/jobs?search={tag}")
    check(
        "search finds the new job",
        s == 200 and (b or {}).get("meta", {}).get("total") == 1,
        f"status {s} body={str(b)[:120]}",
    )
    s, _, b, _, _ = call(
        "GET", v1 + "/jobs?page=1&page_size=5&employment_type=full_time&sort_by=created_at&sort_dir=asc"
    )
    check("filter + sort + pagination", s == 200 and len(b["data"]) <= 5, f"status {s}")
    s, _, b, _, _ = call("GET", v1 + f"/jobs/{job_id}")
    check("get job by id", s == 200 and b["data"]["title"].endswith(tag), f"status {s}")
    s, *_ = call("PATCH", v1 + f"/jobs/{job_id}", {"title": "Hijack attempt"}, token=rec2_tok)
    check("other recruiter cannot edit job (403)", s == 403, f"status {s}")
    s, *_ = call("PATCH", v1 + f"/jobs/{job_id}", {"location": "Remote (India)"}, token=rec_tok)
    check("owner edits job", s == 200, f"status {s}")

    app_body = {
        "cover_letter": "Hello",
        "resume_text": "Audit candidate resume text, long enough to pass validation.",
    }
    s, *_ = call("POST", v1 + f"/jobs/{job_id}/applications", app_body, token=rec_tok)
    check("recruiter cannot apply (403)", s == 403, f"status {s}")
    s, _, b, _, _ = call("POST", v1 + f"/jobs/{job_id}/applications", app_body, token=cand_tok)
    app_id = ((b or {}).get("data") or {}).get("id")
    check("candidate applies", s == 201 and bool(app_id), f"status {s}")
    s, *_ = call("POST", v1 + f"/jobs/{job_id}/applications", app_body, token=cand_tok)
    check("duplicate application -> 409", s == 409, f"status {s}")
    # race: two simultaneous applications by a second candidate must give exactly one 201 and no 500
    s, _, b, _, _ = reg(f"audit-cand2-{tag}@tensorflow.example.com", "candidate")
    c2 = ((b or {}).get("data") or {}).get("access_token")
    with ThreadPoolExecutor(max_workers=4) as ex:
        codes = list(
            ex.map(
                lambda _: call("POST", v1 + f"/jobs/{job_id}/applications", app_body, token=c2)[0], range(4)
            )
        )
    check(
        "concurrent duplicate applications: one 201, rest 409, no 5xx",
        codes.count(201) == 1 and not any(c >= 500 for c in codes),
        f"codes={codes}",
    )
    s, _, b, _, _ = call("GET", v1 + "/applications/mine", token=cand_tok)
    check(
        "candidate sees own application",
        s == 200 and any(a["id"] == app_id for a in b["data"]),
        f"status {s}",
    )
    s, *_ = call("GET", v1 + f"/jobs/{job_id}/applications", token=rec2_tok)
    check("other recruiter cannot list applicants (403)", s == 403, f"status {s}")
    s, _, b, _, _ = call("GET", v1 + f"/jobs/{job_id}/applications", token=rec_tok)
    check("owner lists applicants", s == 200 and len(b["data"]) >= 1, f"status {s}")
    s, *_ = call("PATCH", v1 + f"/applications/{app_id}/status", {"status": "accepted"}, token=cand_tok)
    check("candidate cannot change status (403)", s == 403, f"status {s}")
    s, *_ = call("PATCH", v1 + f"/applications/{app_id}/status", {"status": "accepted"}, token=rec2_tok)
    check("other recruiter cannot change status (403)", s == 403, f"status {s}")
    s, *_ = call("PATCH", v1 + f"/applications/{app_id}/status", {"status": "bogus"}, token=rec_tok)
    check("invalid status -> 422", s == 422, f"status {s}")
    s, _, b, _, _ = call(
        "PATCH", v1 + f"/applications/{app_id}/status", {"status": "reviewed"}, token=rec_tok
    )
    check("owner changes status", s == 200 and b["data"]["status"] == "reviewed", f"status {s}")
    if ai:
        s, _, b, _, ms = call(
            "POST",
            v1 + "/ai/job-description",
            {"role_title": "QA Engineer", "experience_level": "mid", "key_skills": ["Python"]},
            token=rec_tok,
            timeout=60,
        )
        text = ((b or {}).get("data") or {}).get("generated_description", "")
        check(
            "AI job description (recruiter)",
            s == 200 and len(text) > 50,
            f"status {s} {json.dumps((b or {}).get('error'))[:160]}",
        )
        check(
            "AI output is from a real model, not the mock fallback",
            "MockLLMProvider" not in text,
            "the API is serving mock text; AI_PROVIDER/AI_API_KEY are not applied",
            warn_only=True,
        )
        print(f"       LLM latency {ms:.0f}ms")
    s, *_ = call(
        "POST",
        v1 + "/ai/job-description",
        {"role_title": "QA", "experience_level": "mid", "key_skills": ["Python"]},
        token=cand_tok,
    )
    check("candidate cannot use AI endpoint (403)", s == 403, f"status {s}")
    s, *_ = call("DELETE", v1 + f"/jobs/{job_id}", token=rec2_tok)
    check("other recruiter cannot delete job (403)", s == 403, f"status {s}")
    s, *_ = call("DELETE", v1 + f"/jobs/{job_id}", token=rec_tok)
    check("owner deletes job (204)", s == 204, f"status {s}")
    s, *_ = call("GET", v1 + f"/jobs/{job_id}")
    check("deleted job is gone (404)", s == 404, f"status {s}")


def frontend_checks(frontend):
    print("\n== Frontend ==")
    for path in ("/", "/jobs", "/login", "/some/deep/link"):
        s, h, _, text, ms = call("GET", frontend + path)
        check(f"frontend {path} serves the SPA", s == 200 and '<div id="root"' in text, f"status {s}")
    s, h, _, _, _ = call("GET", frontend)
    check("frontend HSTS", "strict-transport-security" in h, "missing", True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("api")
    ap.add_argument("frontend")
    ap.add_argument(
        "--write", action="store_true", help="run the end-to-end functional flow (creates test data)"
    )
    ap.add_argument("--ai", action="store_true", help="include one LLM call (needs --write)")
    ap.add_argument("--load", type=int, default=200, help="requests per endpoint for the throughput test")
    ap.add_argument("--workers", type=int, default=20)
    a = ap.parse_args()
    api, fe = a.api.rstrip("/"), a.frontend.rstrip("/")

    s, _, _, _, ms = call("GET", api + "/health", timeout=60)
    check("API reachable", s == 200, f"status {s}")
    print(f"       first request {ms:.0f}ms")
    if s != 200:
        return 1
    frontend_checks(fe)
    if a.write:
        functionality(api, a.ai)
    else:
        print("\n(functional flow skipped; add --write to run it)")
    security(api, fe)
    availability_and_latency(api)
    throughput(api, a.load, a.workers)

    n = {k: sum(1 for r in results if r[0] == k) for k in (PASS, WARN, FAIL)}
    print(f"\n{n[PASS]} passed, {n[WARN]} warnings, {n[FAIL]} failed")
    for lvl, name, detail in results:
        if lvl != PASS:
            print(f"  {lvl}: {name} - {detail}")
    return 1 if n[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())

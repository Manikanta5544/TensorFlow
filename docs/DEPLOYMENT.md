# Deployment Guide

Free, no credit card, no sleeping API. Two platforms: **Vercel** (frontend and API) and **Neon** (Postgres). Rationale: ADR-005 in [DECISIONS.md](DECISIONS.md). Time: about 20 minutes.

```
Browser ──▶ Vercel static SPA (frontend/) ──VITE_API_URL──▶ Vercel Function (backend/, FastAPI, sin1)
                                                                  │ psycopg3, TLS, pooled
                                                                  ▼
                                                  Neon Postgres 16 (Singapore, PgBouncer pooler)
```

## Before you start: shared free-tier limits

- **Vercel Hobby** quotas are per *account*, not per project: 1M function invocations, 4 Active CPU-hours, 100 GB transfer each month. Hobby is for non-commercial use.
- **Neon free** quotas are per *project*: 100 compute-hours, 1 GB storage. Give this app its **own Neon project**; do not reuse another app's.
- This setup needs no keep-alive pings: serverless has no sleeping process, and Neon wakes in about a second.

## 1. Database (Neon)

1. Create a new project, region **AWS Asia Pacific (Singapore)**, Postgres 16.
2. **Connect** → copy two strings, both with `sslmode=require`:
   - **Direct** (pooling off) → `<DIRECT_URL>`
   - **Pooled** (pooling on, host contains `-pooler`) → `<POOLED_URL>`

## 2. Schema and demo data (from your laptop, once)

Use Python 3.12 or 3.13.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DATABASE_URL='<DIRECT_URL>'                        # PowerShell: $env:DATABASE_URL='<DIRECT_URL>'
export JWT_SECRET_KEY='any-string-of-at-least-32-characters-for-local-use'
alembic upgrade head
python -m seed.seed
```

Demo logins (password `DemoPass123!`): `recruiter1@tensorflow.example.com`, `candidate1@tensorflow.example.com`.
Reset to a clean demo later: `python -m seed.seed --reset --confirm` (deletes everything, then reseeds identically).

## 3. API (Vercel)

1. **Add New → Project**, import this repo, name it e.g. `tensorflow-api`.
2. **Root Directory: `backend`**. Framework preset: FastAPI/Other. Entrypoint `index.py` is picked up automatically; `vercel.json` pins the region to `sin1`; `.python-version` pins Python 3.12.
3. Environment variables (Production):

   | Variable | Value |
   |---|---|
   | `APP_ENV` | `production` |
   | `DATABASE_URL` | `<POOLED_URL>` |
   | `JWT_SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
   | `CORS_ORIGINS` | your frontend URL, e.g. `https://tensor-flow-eight.vercel.app` (https, no trailing slash) |
   | `AI_PROVIDER` | `openai_compatible` (or `mock` for no LLM) |
   | `AI_API_KEY` | your Groq key (mark Sensitive) |
   | `AI_BASE_URL` | `https://api.groq.com/openai/v1` |
   | `AI_MODEL` | `llama-3.3-70b-versatile` |
   | `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` (no refresh tokens, so keep it short) |
   | `AI_DAILY_LIMIT_PER_USER` / `AI_DAILY_LIMIT_GLOBAL` | optional, default `20` / `300` AI calls per 24 h |

   `DIRECT_DATABASE_URL` is only for migrations on your laptop or CI; do not set it on Vercel.
4. Deploy. Note the URL → `<API_URL>`. If the build fails at boot with `Unsafe production configuration`, the guard is rejecting a placeholder secret, a non-https/localhost CORS origin or a non-Postgres URL: fix the variable.

## 4. Frontend (Vercel)

In the existing frontend project set `VITE_API_URL=<API_URL>` (no trailing slash, no `/api/v1`; the app appends it) and redeploy, since it is baked in at build time.

## 5. Verify

```bash
cd backend
python -m scripts.smoke_live <API_URL> <FRONTEND_URL>
```

All checks must pass (liveness, DB readiness, seeded jobs, login, token auth, RBAC rejection, CORS allow/deny, frontend and SPA deep link).

### Full audit (functionality, security, latency, throughput, availability)

```bash
python -m scripts.live_audit <API_URL> <FRONTEND_URL>                 # read-only
python -m scripts.live_audit <API_URL> <FRONTEND_URL> --write --ai    # + end-to-end flow (creates test accounts, one LLM call)
```

`--write` leaves `audit-*@tensorflow.example.com` accounts behind; `python -m seed.seed --reset --confirm` clears them. FAIL fails the run; WARN is informational.

## 6. CI post-deploy check

GitHub → Settings → Secrets → Actions: secret `BACKEND_URL` = `<API_URL>`. After each push to `main` the pipeline polls `/health` and `/ready` for up to 3 minutes (the deploy may still be building). Without the secret the job skips. Point it at the **new** Vercel API URL; a stale URL (for example the old Render service) makes this job fail.

## If the API returns 500 or 503

- **503 with JSON `{"status":"misconfigured",...}`**: the app could not start. The body names the invalid setting (never its value) or the missing module. Fix that variable in Vercel (check it is ticked for **Production**), then redeploy: env changes only apply to new deployments.
- **500 `FUNCTION_INVOCATION_FAILED`** (no JSON): the entrypoint itself did not load, usually because dependencies were not installed. Vercel reads `backend/pyproject.toml` when it exists, so its `[project] dependencies` must list every runtime package (a test keeps it identical to `requirements.txt`). Check Root Directory is `backend`, then Vercel → Deployments → latest → **Build Logs** (does the install step list fastapi, sqlalchemy, psycopg?) and **Runtime Logs** (look for `ModuleNotFoundError`).
- Changing dependencies: edit **both** `requirements.txt` and `pyproject.toml`; `tests/test_dependency_manifests.py` fails the build if they differ.
- **401/HTML page**: Vercel Deployment Protection is on for that URL; use the production domain or disable protection for Production.
- `VITE_API_URL` shows a "public prefix" warning in Vercel. That is expected: the API URL is public by design and must be exposed to the browser. Never put a secret in a `VITE_` variable.

## Operations

- **Deploy:** push to `main`; Vercel builds from Git. **Roll back:** promote the previous deployment in the Vercel dashboard.
- **Migrations:** never at request time. Run `alembic upgrade head` with `DATABASE_URL=<DIRECT_URL>` before or right after merging a schema change.
- **Rotate `JWT_SECRET_KEY`:** change it in Vercel and redeploy; every session is invalidated.
- **Rotate the DB password:** reset in Neon, update `DATABASE_URL` in Vercel and redeploy.
- **Monitoring:** `.github/workflows/uptime.yml` probes `/health` every 30 minutes and `/ready` daily using the `BACKEND_URL` secret, and a failure emails you. Optionally add UptimeRobot on `<API_URL>/health` for 5-minute alerts. This is alerting, not keep-alive: nothing here sleeps. `/ready` is the deep check; calling it often keeps Neon awake and uses compute hours.
- **Logs:** Vercel → project → Logs (structured, with a request id).

## Known limitations

- **Open registration.** AI calls are capped per user and globally per day (stored in the database, so it works across instances), but other endpoints have no rate limit.
- **No general rate limiting.** Serverless instances do not share memory, so an in-process limiter would not work. Mitigate with a Vercel WAF rate-limit rule if your plan offers it, or add Redis.
- **24-hour access tokens, no refresh rotation** (ADR-004).
- **Hobby plan is non-commercial**, and quotas are shared across your Vercel account.
- Python on Vercel is a function: 4.5 MB request bodies, read-only filesystem, no background tasks.

# TensorFlow AI Job Board

> AI-assisted Job Board built with FastAPI, React, PostgreSQL, and LLM-powered job description generation.

![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688)
![React](https://img.shields.io/badge/React-19-61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-5-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-336791)

## Overview

A job board with two roles. Recruiters post jobs, draft descriptions with an LLM (Groq, via an OpenAI-compatible API) and review applicants. Candidates search jobs, apply once per job and track their status.

It is a single-developer portfolio project: one FastAPI service, one React SPA, one Postgres database, all on free tiers. What it shows is the engineering around the features: layered backend, role-based access, concurrency-safe applications, CI, and a deployment that stays up. What it does not have is listed under [Known limitations](#known-limitations).

**Live Demo:** [TensorFlow AI](https://tensor-flow-eight.vercel.app)

**API Documentation:** [Swagger UI](https://tensorflow-api.vercel.app/api/docs)  
**Production review:** [docs/PRODUCTION_REVIEW.md](docs/PRODUCTION_REVIEW.md) (measured results and open risks)

## Architecture Philosophy

The backend is split by feature (`auth`, `jobs`, `applications`, `ai`), and each feature has the same four layers: API, application service, domain, infrastructure. The frontend is organised by feature too. Details and the reasoning are in [ARCHITECTURE.md](docs/ARCHITECTURE.md) and [DECISIONS.md](docs/DECISIONS.md).

## Stack

| Layer | Choice |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, PostgreSQL |
| Frontend | React 19, TypeScript (strict), Vite, TanStack Query, React Hook Form, Zod, Tailwind CSS |
| Auth | JWT (PyJWT), bcrypt |
| AI | OpenAI-compatible provider abstraction (Groq for production, mock provider for testing) |
| Infra | GitHub Actions (CI/CD), Vercel (frontend and API), Neon (Postgres) |

## Highlights

- Production-style layered backend architecture
- Feature-first React frontend
- JWT authentication with role-based authorization
- AI-powered job description generation using an OpenAI-compatible provider abstraction
- Repository, Service, Unit of Work  design patterns
- SQLAlchemy 2.0 with Alembic migrations
- PostgreSQL hosted on Neon
- Structured logging and centralized exception handling
- API versioning and OpenAPI documentation
- Comprehensive validation using Pydantic v2 and Zod
- GitHub Actions CI pipeline
- Automated deployment with GitHub Actions and Vercel

## Features

### Recruiters

- Secure recruiter authentication
- Create, edit, and manage job postings
- AI-assisted job description generation
- Review and manage applications
- Recruiter dashboard

### Candidates

- Secure candidate authentication
- Browse and search job listings
- Filter jobs by multiple criteria
- Submit applications
- Candidate dashboard

## Deployment

| Service | Platform |
|----------|----------|
| Frontend | Vercel |
| Backend | Vercel (FastAPI, Python 3.12) |
| Database | Neon PostgreSQL (Singapore) |
| CI | GitHub Actions |
| API Documentation | FastAPI OpenAPI (Swagger UI) |

## Repository layout

```
tensorflow-ai/
├── backend/          
│   ├── src/
│   │   ├── auth/         
│   │   ├── jobs/
│   │   ├── applications/
│   │   ├── ai/
│   │   └── shared/       
│   ├── tests/
│   ├── migrations/       
│   └── seed/               
├── frontend/         
│   └── src/
│       ├── features/{auth,jobs,applications,dashboard,ai}
│       └── shared/{components,hooks,lib,types,utils}
├── .github/workflows/ci-cd.yml
└── docs/             
```

## Quickstart (local development)

### Prerequisites
- Python 3.12+
- Node.js 20+
- A PostgreSQL database (local, or a free [Neon](https://neon.tech) project — see [DEPLOYMENT.md](docs/DEPLOYMENT.md))


### Backend

```bash
cd backend
```

#### Create a virtual environment

**Linux/macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements-dev.txt

cp .env.example .env

alembic upgrade head
python -m seed.seed

uvicorn src.main:app --reload --port 8000
```

API is now live at `http://localhost:8000`, interactive docs at `http://localhost:8000/api/docs`.

Run the test suite:
```bash
pytest --cov=src --cov-report=term-missing
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

App is now live at `http://localhost:5173` — it proxies `/api` to `localhost:8000` automatically (see `vite.config.ts`), so no `.env` is needed for local dev.

Run lint / typecheck / tests / build:
```bash
npm run lint
npm run typecheck
npm run test
npm run build
```

### Demo accounts (after running the seed script)

| Role | Email | Password |
|---|---|---|
| Recruiter | `recruiter1@tensorflow.example.com` | `DemoPass123!` |
| Candidate | `candidate1@tensorflow.example.com` | `DemoPass123!` |

## Documentation

- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — layered architecture, request lifecycle, module boundaries
- [API.md](docs/API.md) — endpoint reference and response envelope contract
- [DEPLOYMENT.md](docs/DEPLOYMENT.md) — step-by-step Neon + Vercel + CI/CD setup
- [AI_USAGE.md](docs/AI_USAGE.md) — how AI was used to build this, and how AI is used *in* the product
- [DECISIONS.md](docs/DECISIONS.md) — six ADRs covering the major architectural choices
- [CONTRIBUTING.md](docs/CONTRIBUTING.md) — git strategy, commit conventions, local dev workflow

## Design Decisions

To prioritize quality over breadth, the application intentionally focuses on the core hiring workflow. Features such as refresh-token rotation, background workers, real-time notifications, recommendation engines, analytics dashboards, caching layers, and microservices were intentionally excluded to keep the implementation cohesive and production-ready within the project's scope.

The rationale behind each architectural and scope decision is documented in `docs/DECISIONS.md`.

## Known limitations

- Registration is open and unverified (no email verification, no password reset). Abuse is bounded by database-backed rate limits and per-recruiter quotas, not prevented.
- Access tokens live in `localStorage` (ADR-004 explains why not cookies on `*.vercel.app`); the SPA ships an enforced Content Security Policy and tokens can be revoked with sign-out.
- Demo accounts are shared and public; the demo data is reset periodically.
- Rate limiting is fixed-window: a burst up to twice the limit is possible across a window boundary.

## Future Improvements

- Resume parsing and AI-assisted candidate matching
- Semantic job search using vector embeddings
- Email notifications
- OAuth authentication
- Refresh-token rotation
- Background task processing
- WebSocket-based real-time notifications
- Docker Compose for local orchestration
- Observability with Prometheus and Grafana

## License

This project is provided for demonstration and portfolio purposes.

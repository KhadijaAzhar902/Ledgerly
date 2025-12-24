# Ledgerly

**Self-hosted, AI-powered personal finance.** Import bank statements, snap receipts, set budgets,
track investments, and ask questions like *"how much did I spend on dining last month?"*. Your data
stays on your own server.

[![CI](https://img.shields.io/badge/ci-github_actions-blue)](.github/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![PostgreSQL](https://img.shields.io/badge/postgresql-17-336791)
![License](https://img.shields.io/badge/license-MIT-green)

## Features

| Area | What it does |
|---|---|
| **Accounts & transactions** | Several accounts and currencies, live balances, tags, notes, search, filters, CSV export |
| **Smart import** | CSV statements from almost any bank: finds the columns, delimiter and date format, and skips rows already imported |
| **Auto-categorization** | Your own keyword rules first, then built-in rules, then Claude for whatever is left |
| **Receipt scanning** | Upload a photo, PDF or text receipt; merchant, date, total and line items become an expense |
| **Budgets** | Monthly limits per category with rollover and live alerts at 80% and 100% |
| **Recurring payments** | Finds subscriptions and bills in your history and posts them when they fall due |
| **Anomaly detection** | Flags unusually large spending per category with a robust (median/MAD) score |
| **Finance assistant** | Plain-English questions become a validated query spec; the model never writes SQL |
| **Investments** | Holdings, prices, market value and gains |
| **Multi-currency** | Reports, budgets, anomalies and the assistant convert everything to your base currency |
| **Live dashboard** | Server-rendered with HTMX and Tailwind; alerts arrive over WebSockets, even from the worker |
| **CLI** | `ledgerly import`, `report`, `ask`, `seed-demo`, `rates refresh`, `serve` and more |

**AI is optional.** Every AI feature has a non-AI path, so Ledgerly works fully offline. When the
main model is down, Ledgerly retries on a fallback model. A safety refusal is never retried or worked
around ([details](docs/ai.md)).

## Architecture

```mermaid
flowchart LR
    B["Browser · HTMX"] --> API
    X["API clients"] --> API
    CLI["CLI"] --> S
    subgraph API["FastAPI app"]
        R["routers · web pages<br/>WebSocket alerts"]
    end
    R --> S["services<br/>business logic"]
    W["ARQ worker<br/>receipts · nightly jobs"] --> S
    S --> DB[("PostgreSQL")]
    S --> AI["Claude API"]
    R <-->|"jobs · events"| RD[("Redis")]
    W <--> RD
```

The API, the worker and the CLI share one service layer, so every operation behaves the same
whichever way it is started. There is more in [docs/architecture.md](docs/architecture.md):
components, data model, request flows and design decisions.

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.12+ (tested on 3.12 and 3.13) |
| Web | FastAPI, Pydantic v2, uvicorn |
| Data | SQLAlchemy 2.0 (async), Alembic, PostgreSQL 17 (asyncpg) or SQLite (aiosqlite) |
| Jobs & events | Redis 7, ARQ, Redis pub/sub |
| AI | Claude API through the `anthropic` SDK: structured outputs, model fallback |
| Auth | JWT (PyJWT), Argon2 password hashing (pwdlib) |
| Frontend | Jinja2, HTMX, Tailwind, WebSockets |
| CLI | Typer, Rich |
| Observability | Structured JSON logs, request ids, OpenTelemetry traces (optional) |
| Quality | pytest, pytest-asyncio, Hypothesis, Ruff, mypy (strict), pre-commit |
| Delivery | Docker (multi-stage, non-root), Docker Compose, Caddy, GitHub Actions, MkDocs |

## Quick start

```bash
uv venv && uv pip install -e ".[dev]"
cp .env.example .env
ledgerly seed-demo            # demo@ledgerly.dev / demo-password
ledgerly serve --reload       # http://127.0.0.1:8000, API docs at /docs
```

On Windows PowerShell, the same steps:

```powershell
uv venv; uv pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\ledgerly seed-demo
.\.venv\Scripts\ledgerly serve --reload
```

With Docker (PostgreSQL, Redis, API and worker):

```bash
cp .env.example .env          # set LEDGERLY_SECRET_KEY and POSTGRES_PASSWORD
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api ledgerly seed-demo
```

For production with HTTPS, follow the [deployment guide](docs/deployment.md).

### Turning on AI features

```bash
ant auth login                # or: export ANTHROPIC_API_KEY=...
# in .env:
LEDGERLY_AI_ENABLED=true
python scripts/verify_ai.py   # three small real calls, plus a simulated outage
```

The defaults are `claude-opus-5-5`, with `claude-sonnet-5-5` as the fallback, at low effort.

## Configuration

All settings are `LEDGERLY_*` environment variables (or entries in `.env`). The ones you are most
likely to change:

| Variable | Default | Purpose |
|---|---|---|
| `LEDGERLY_ENVIRONMENT` | `development` | `production` enables JSON logs and secure cookies, and requires a real secret |
| `LEDGERLY_SECRET_KEY` | development value | Signs tokens |
| `LEDGERLY_DATABASE_URL` | SQLite file | `postgresql+asyncpg://...` for PostgreSQL |
| `LEDGERLY_REDIS_URL` | `redis://localhost:6379/0` | Worker queue and live events |
| `LEDGERLY_BASE_CURRENCY` | `USD` | Default currency for new users |
| `LEDGERLY_AI_ENABLED` | `false` | Turns on Claude features |

The full list is in [docs/deployment.md](docs/deployment.md#configuration).

## API

A REST API under `/api/v1` with Bearer tokens, plus a WebSocket at `/ws/alerts`. A running server
serves interactive docs at `/docs`. See [docs/api.md](docs/api.md) for every endpoint with real
examples, and [docs/openapi.json](docs/openapi.json) for the schema.

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login \
  -d 'username=demo@ledgerly.dev&password=demo-password' | jq -r .access_token)
curl -s localhost:8000/api/v1/insights/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"question": "how much did I spend on dining last month?"}'
```

## Project layout

```
src/ledgerly/
  api/          REST endpoints (FastAPI routers) and the WebSocket
  ai/           Claude client (failure policy) and prompts
  models/       SQLAlchemy models
  schemas/      Pydantic request and response models
  services/     business logic: import, categorize, budgets, reports, recurring, anomalies,
                currency, investments, assistant, receipts, notifications
  web/          HTMX dashboard (templates and static files)
  workers/      ARQ jobs and cron schedule
  cli.py        Typer command-line interface
  telemetry.py  optional OpenTelemetry tracing
migrations/     Alembic migrations
tests/          pytest suite (SQLite by default, PostgreSQL with LEDGERLY_TEST_DATABASE_URL)
scripts/        verify_ai.py, export_openapi.py
deploy/         Caddy overlay for HTTPS
docs/           MkDocs documentation site
```

## Development

```bash
make lint       # ruff + mypy (strict)
make test       # pytest with coverage
make run        # dev server with reload
make worker     # ARQ worker (needs Redis)
make docs       # documentation site at http://127.0.0.1:8000
```

To run the tests against PostgreSQL instead of SQLite:

```bash
docker run -d --name ledgerly-pg -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:17-alpine
LEDGERLY_TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@localhost:55432/postgres pytest
```

CI runs lint, the test suite on Python 3.12 and 3.13 against both SQLite and PostgreSQL, the
migration checks and a Docker build. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

| Guide | Contents |
|---|---|
| [Getting started](docs/getting-started.md) | Install, demo data, importing your own statements |
| [Architecture](docs/architecture.md) | Components, data model, flows, decisions, known limits |
| [AI features](docs/ai.md) | What Claude does, failure policy, privacy, cost |
| [API reference](docs/api.md) | Every endpoint, with examples |
| [Deployment](docs/deployment.md) | Docker Compose, HTTPS, configuration, backups, upgrades, scaling |

## License

MIT, see [LICENSE](LICENSE).

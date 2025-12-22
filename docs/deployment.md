# Deployment

Ledgerly runs as four containers: PostgreSQL, Redis, the API and the background worker. Caddy can be
added in front for HTTPS. Everything below was tested with Docker Compose v5 and PostgreSQL 17.

```mermaid
flowchart LR
    U["Users"] -->|"HTTPS 443"| C["Caddy<br/>TLS · HSTS · gzip"]
    C -->|"HTTP + WebSocket"| A["api<br/>uvicorn :8000"]
    A --> D[("db<br/>PostgreSQL 17<br/>volume pgdata")]
    A --> R[("redis<br/>queue + pub/sub")]
    W["worker<br/>ARQ"] --> D
    W --> R
    A --- V[("volume uploads")]
    W --- V
```

## Requirements

- A Linux server with Docker Engine and Docker Compose v2.24 or newer (for `!reset` in the overlay).
- 1 vCPU and 1 GB RAM is enough for a household; PostgreSQL and the API take most of it.
- For HTTPS: a domain name whose DNS points at the server, and ports 80 and 443 open.

## 1. Configure

```bash
git clone <your repository> ledgerly && cd ledgerly
cp .env.example .env
```

Edit `.env`. At a minimum:

```bash
LEDGERLY_ENVIRONMENT=production
LEDGERLY_SECRET_KEY=<output of: python -c "import secrets; print(secrets.token_urlsafe(48))">
POSTGRES_PASSWORD=<another long random value>
LEDGERLY_BASE_CURRENCY=EUR          # your currency
LEDGERLY_DOMAIN=money.example.com   # only with the Caddy overlay
```

With `LEDGERLY_ENVIRONMENT=production` the app writes JSON logs, marks the session cookie `Secure`,
and **refuses to start** with the default secret key.

`POSTGRES_PASSWORD` is applied when the database volume is first created. To change it later,
change it inside PostgreSQL (`ALTER USER ledgerly PASSWORD '...'`) as well as in `.env`.

## 2. Start

With HTTPS (recommended):

```bash
docker compose -f docker-compose.yml -f deploy/compose.caddy.yml up -d --build
docker compose -f docker-compose.yml -f deploy/compose.caddy.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f deploy/compose.caddy.yml exec api ledgerly create-user you@example.com
```

Caddy obtains a Let's Encrypt certificate for `LEDGERLY_DOMAIN` on first start. In this mode the API
port is not published at all: only Caddy can reach it.

Without Caddy (a private network, or behind your own proxy):

```bash
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api ledgerly create-user you@example.com
```

The API then listens on port 8000.

To save typing, set `COMPOSE_FILE=docker-compose.yml:deploy/compose.caddy.yml` in your shell or in
`.env`, and plain `docker compose ...` uses both files.

## 3. Check it

```bash
docker compose ps                      # db, redis, api, worker: healthy
curl https://money.example.com/health  # {"status":"ok","version":"1.0.0"}
```

| Container | Health check |
|---|---|
| `db` | `pg_isready` |
| `redis` | `redis-cli ping` |
| `api` | `GET /health`, which also runs `SELECT 1` against the database |
| `worker` | `arq --check`, which reads the health key the worker writes every 30 seconds |

All services use `restart: unless-stopped`. `/health` answers `GET` and `HEAD`, so any uptime
monitor can use it.

## Configuration

Every setting is an environment variable with the `LEDGERLY_` prefix, read from the environment or
from `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `LEDGERLY_ENVIRONMENT` | `development` (`production` in the Docker image) | `development`, `test` or `production` |
| `LEDGERLY_SECRET_KEY` | a development value | Signs tokens. **Required in production** |
| `LEDGERLY_DATABASE_URL` | `sqlite+aiosqlite:///./ledgerly.db` | Set by Compose to the `db` container |
| `LEDGERLY_REDIS_URL` | `redis://localhost:6379/0` | Job queue and live events |
| `LEDGERLY_BASE_CURRENCY` | `USD` | Default currency for new users |
| `LEDGERLY_UPLOAD_DIR` | `./uploads` | Receipt files (`/app/uploads` in Docker) |
| `LEDGERLY_MAX_UPLOAD_MB` | `10` | Largest CSV or receipt upload |
| `LEDGERLY_ACCESS_TOKEN_MINUTES` | `60` | Access token lifetime |
| `LEDGERLY_REFRESH_TOKEN_DAYS` | `14` | Refresh token lifetime |
| `LEDGERLY_JWT_ALGORITHM` | `HS256` | Token signing algorithm |
| `LEDGERLY_RATE_LIMIT_PER_MINUTE` | `120` | Requests per client IP per minute on `/api/`; `0` turns it off |
| `LEDGERLY_BUDGET_ALERT_THRESHOLDS` | `[80, 100]` | Percentages that trigger a budget alert |
| `LEDGERLY_ANOMALY_Z_THRESHOLD` | `3.5` | How unusual a transaction must be to be flagged |
| `LEDGERLY_AI_ENABLED` | `false` | Turns on Claude features |
| `LEDGERLY_AI_MODEL` | `claude-opus-5-5` | Main model |
| `LEDGERLY_AI_FALLBACK_MODEL` | `claude-sonnet-5-5` | Used when the main model is down; never after a refusal |
| `LEDGERLY_AI_TIMEOUT_SECONDS` | `60` | Per-request timeout for Claude |
| `LEDGERLY_OTEL_ENDPOINT` | empty (off) | OTLP/HTTP collector URL for traces |
| `LEDGERLY_OTEL_SERVICE_NAME` | `ledgerly` | Service name in traces |
| `LEDGERLY_DEBUG` | `false` | FastAPI debug mode; never in production |
| `ANTHROPIC_API_KEY` | | Claude credentials on a server |
| `POSTGRES_PASSWORD` | `ledgerly` | Database password (Compose) |
| `LEDGERLY_DOMAIN` | | Public host name (Caddy overlay) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies whose `X-Forwarded-For` uvicorn trusts; the overlay sets `*` |

## AI features

```bash
# in .env
LEDGERLY_AI_ENABLED=true
ANTHROPIC_API_KEY=sk-ant-...
```

Then `docker compose up -d` to restart with the new settings. To check the key and the fallback
path with real calls:

```bash
docker compose exec -T api python - < scripts/verify_ai.py
```

See [AI features](ai.md) for what is sent to the API and how failures and refusals are handled.

## Upgrades

```bash
git pull
docker compose up -d --build
docker compose exec api alembic upgrade head
```

Take a backup first. Migrations are tested in CI against PostgreSQL 17: upgrade, `alembic check`
(models and migrations agree) and a full downgrade.

To roll back the schema one step: `docker compose exec api alembic downgrade -1`, then deploy the
previous image.

## Backups

Two things hold data: the `pgdata` volume (the database) and the `uploads` volume (receipt files).

```bash
# Database: a compressed custom-format dump
docker compose exec -T db pg_dump -U ledgerly -Fc ledgerly > ledgerly-$(date +%F).dump

# Receipt files
docker run --rm -v ledgerly_uploads:/data -v "$PWD:/backup" alpine \
  tar czf /backup/uploads-$(date +%F).tgz -C /data .
```

Restore into a fresh database:

```bash
docker compose exec -T db createdb -U ledgerly ledgerly_restore
docker compose exec -T db pg_restore -U ledgerly -d ledgerly_restore --no-owner < ledgerly-2027-05-01.dump
```

Then point `LEDGERLY_DATABASE_URL` at it, or drop the old database and restore under the name
`ledgerly`. Restore uploads with `tar xzf` into the `ledgerly_uploads` volume the same way.

Run the backup from cron, keep copies off the server, and test a restore now and then. The dump
and restore commands above were tested end to end: the restored database had the same rows and
the same migration version.

## Monitoring

| Signal | Where |
|---|---|
| Liveness | `GET /health`; container health in `docker compose ps` |
| Logs | `docker compose logs -f api worker`: JSON lines with `request_id`, level and logger |
| Request tracing | Send `X-Request-ID` from your proxy or client; it appears in the response and in every log line |
| Traces | Set `LEDGERLY_OTEL_ENDPOINT` (e.g. `http://otel-collector:4318`): FastAPI and SQLAlchemy spans over OTLP/HTTP |
| Nightly job | The worker logs `nightly run: {'posted': ..., 'detected': ..., 'anomalies': ..., 'alerts': ...}` |

## Security checklist

- [ ] `LEDGERLY_ENVIRONMENT=production` and a random `LEDGERLY_SECRET_KEY` (48+ characters).
- [ ] A random `POSTGRES_PASSWORD`; the database port is never published.
- [ ] HTTPS in front (the Caddy overlay sets HSTS).
- [ ] `FORWARDED_ALLOW_IPS=*` only when nothing but your proxy can reach port 8000.
- [ ] `.env` readable only by the deploying user (`chmod 600 .env`); it is in `.gitignore`.
- [ ] Backups scheduled and a restore tested.
- [ ] `docker compose pull && docker compose up -d --build` regularly for security updates.

The containers run as a non-root user (`ledgerly`, uid 1000).

## Scaling

One API process and one worker serve a household or a small team comfortably. To go further:

- **More API processes:** run several `api` replicas behind the proxy. Live events already work
  across processes (they go through Redis pub/sub). The rate limiter counts per process, so move rate
  limiting to the proxy (Caddy's `rate_limit` module, nginx `limit_req`) or a shared store.
- **More workers:** start more `worker` containers; ARQ hands each job to exactly one of them.
  Cron jobs run once, because ARQ takes a lock per run.
- **Database:** the usual PostgreSQL tuning applies. The busiest query, transactions by user and
  date, is covered by an index.

## Running without Docker

```bash
uv venv && uv pip install -e .
export LEDGERLY_ENVIRONMENT=production LEDGERLY_SECRET_KEY=... \
       LEDGERLY_DATABASE_URL=postgresql+asyncpg://ledgerly:...@localhost/ledgerly
alembic upgrade head
uvicorn ledgerly.main:app --host 127.0.0.1 --port 8000 --proxy-headers
arq ledgerly.workers.tasks.WorkerSettings        # in a second service
```

Run both under systemd (or another supervisor) and put a TLS proxy in front.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| API exits with `set LEDGERLY_SECRET_KEY to a long random value in production` | The secret key is still the default; set it in `.env` |
| `relation "users" does not exist` | Migrations have not run: `docker compose exec api alembic upgrade head` |
| Receipts stay `pending` | The worker is not running or cannot reach Redis: `docker compose logs worker` |
| A receipt is `failed` with `no Claude credentials` | AI is on but no key is set: add `ANTHROPIC_API_KEY` or turn AI off; then `POST /receipts/{id}/retry` |
| Every user is rate limited at once | The API sees the proxy's IP for everyone: set `FORWARDED_ALLOW_IPS` as above |
| Caddy cannot get a certificate | DNS for `LEDGERLY_DOMAIN` does not point at the server, or port 80 is blocked |
| `password authentication failed for user "ledgerly"` | `POSTGRES_PASSWORD` changed after the volume was created; see Configure |

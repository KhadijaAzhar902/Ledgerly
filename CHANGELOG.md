# Changelog

All notable changes to Ledgerly. The format follows [Keep a Changelog](https://keepachangelog.com/).

## 1.0.0

First stable release.

### Features

- Accounts, transactions, categories, keyword rules, tags, notes, search, filters and CSV export
- CSV import that detects columns, delimiter and date format, with duplicate protection
- Auto-categorization: user rules, built-in keywords, then Claude
- Receipt scanning for images, PDFs and plain text
- Monthly budgets with rollover, and live alerts at 80% and 100%
- Recurring payment detection and scheduled posting
- Anomaly detection with a robust (median/MAD) z-score
- Natural-language finance assistant (Claude or a rule-based parser) that never generates SQL
- Investments and portfolio valuation
- Multi-currency: reports, budgets, anomalies and the assistant convert to the base currency
- HTMX dashboard with live WebSocket alerts; worker events reach it through Redis pub/sub
- Typer CLI, ARQ worker with nightly and half-hourly jobs

### AI

- Structured outputs with JSON schemas for every Claude call
- Fallback to a second model on overload, rate limits, server errors, timeouts and connection
  errors; refusals are final and are not worked around
- `scripts/verify_ai.py` checks real calls and the fallback path

### Operations

- Alembic migrations, tested on PostgreSQL 17 (upgrade, check, downgrade)
- Docker image (multi-stage, non-root) and Docker Compose with health checks for every service
- Caddy overlay for HTTPS with trusted forwarded headers
- Structured JSON logs with request ids; optional OpenTelemetry tracing
- `GET`/`HEAD /health` with a database check
- GitHub Actions: lint, type check, tests on Python 3.12 and 3.13 against SQLite and PostgreSQL,
  OpenAPI drift check, Docker build
- MkDocs site with architecture, AI, API and deployment guides

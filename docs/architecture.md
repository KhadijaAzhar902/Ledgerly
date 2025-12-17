# Architecture

Ledgerly is one Python package (`src/ledgerly`) with three entry points: the FastAPI app, the ARQ
worker and the Typer CLI. All three share the same services, models and database session code.
That is why a job can be started from the API, from the worker or from the CLI and behave the
same way everywhere.

## System overview

```mermaid
flowchart LR
    subgraph Clients
        B["Browser<br/>HTMX dashboard"]
        A["API clients<br/>REST + JSON"]
        C["CLI<br/>ledgerly ..."]
    end

    subgraph App["API process · uvicorn"]
        MW["Middleware<br/>request id · security headers<br/>access log · rate limit"]
        R["api/ routers<br/>web/ pages"]
        WS["/ws/alerts<br/>WebSocket manager"]
        RL["Redis relay<br/>background task"]
    end

    subgraph Core["Shared core"]
        S["services/<br/>business logic"]
        AI["ai/ client<br/>Claude API"]
        M["models/ + db.py<br/>SQLAlchemy async"]
    end

    W["ARQ worker<br/>jobs + cron"]
    PG[("PostgreSQL 17<br/>or SQLite")]
    RD[("Redis 7<br/>queue + pub/sub")]
    FS[("uploads volume<br/>receipt files")]
    CL["Claude API<br/>claude-opus-5-5<br/>fallback claude-sonnet-5-5"]
    OT["OTLP collector<br/>optional"]

    B --> MW
    A --> MW
    B <-.->|live alerts| WS
    MW --> R --> S
    C --> S
    W --> S
    S --> M --> PG
    S --> AI --> CL
    S --> FS
    R -->|enqueue job| RD
    RD -->|jobs| W
    W -->|publish event| RD
    RD -->|subscribe| RL --> WS
    App -.->|traces| OT
```

| Process | Started by | Does |
|---|---|---|
| API | `uvicorn ledgerly.main:app` or `ledgerly serve` | REST API, HTMX dashboard, WebSocket alerts, enqueues jobs |
| Worker | `arq ledgerly.workers.tasks.WorkerSettings` | Receipt processing, AI categorization, the nightly run |
| CLI | `ledgerly <command>` | Admin and scripting: create users, import, reports, demo data |

Redis is optional in development. Without it, the API processes receipts inline and sends alerts
straight to the sockets connected to that process.

## Code layers

Dependencies point one way only, downwards. Services never import FastAPI, which is why the CLI and
the worker can call them directly.

```mermaid
flowchart TB
    subgraph Entry["Entry points"]
        api["api/ · web/"]
        cli["cli.py"]
        wk["workers/tasks.py"]
    end
    deps["deps.py<br/>auth · ownership checks · session"]
    sch["schemas/<br/>Pydantic v2 in/out models"]
    svc["services/<br/>importer · categorizer · budgets · reports · recurring<br/>anomalies · currency · investments · nl_query · receipts · notifications"]
    ai["ai/<br/>client.py · prompts.py"]
    mdl["models/<br/>SQLAlchemy 2.0 tables"]
    db["db.py · config.py · security.py"]

    api --> deps
    api --> sch
    api --> svc
    cli --> svc
    wk --> svc
    svc --> ai
    svc --> mdl
    deps --> mdl
    mdl --> db
    ai --> db
```

| Package | Responsibility |
|---|---|
| `config.py` | Typed settings from `LEDGERLY_*` environment variables and `.env`; refuses the default secret in production |
| `db.py` | Async engine and session factory, SQLite foreign-key pragma, `configure_engine()` for tests |
| `security.py` | Argon2 password hashing (pwdlib) and JWT access/refresh tokens (PyJWT) |
| `deps.py` | `CurrentUser` from a Bearer token or the session cookie; `get_owned()` returns 404 for rows of other users |
| `middleware.py` | Request ids, security headers, structured access log, per-IP rate limit on `/api/` |
| `telemetry.py` | Optional OpenTelemetry traces for FastAPI and SQLAlchemy |
| `models/` | Tables; money is `NUMERIC(14,2)`, negative amounts are spending |
| `schemas/` | Validation of every request body and shape of every response |
| `services/` | All business rules |
| `ai/` | The only code that talks to Claude; returns validated JSON or raises `AIUnavailable` |
| `api/` | Thin routers: authenticate, check ownership, call a service, return a schema |
| `web/` | Server-rendered pages (Jinja2 + HTMX + Tailwind) and `alerts.js` for the WebSocket |
| `workers/` | ARQ job functions and cron schedule |

## Data model

Every table except the market-data tables (`price_quotes`, `exchange_rates`) belongs to one user.
Deleting a user cascades to all their data.

```mermaid
erDiagram
    users ||--o{ accounts : owns
    users ||--o{ categories : owns
    users ||--o{ category_rules : owns
    users ||--o{ transactions : owns
    users ||--o{ budgets : owns
    users ||--o{ recurring_payments : owns
    users ||--o{ receipts : owns
    users ||--o{ holdings : owns
    accounts ||--o{ transactions : contains
    accounts ||--o{ recurring_payments : "charged to"
    accounts ||--o{ receipts : "filed under"
    categories ||--o{ transactions : classifies
    categories ||--o{ category_rules : "matched by"
    categories ||--o{ budgets : "limited by"
    categories ||--o| categories : parent
    budgets ||--o{ budget_alerts : raises
    receipts |o--o| transactions : creates

    users {
        int id PK
        string email UK
        string hashed_password
        string base_currency
    }
    accounts {
        int id PK
        int user_id FK
        string name
        string type
        string currency
        numeric opening_balance
        bool archived
    }
    transactions {
        int id PK
        int user_id FK
        int account_id FK
        int category_id FK
        date date
        numeric amount
        string currency
        string description
        string merchant
        json tags
        string source
        string fingerprint
        bool is_anomaly
    }
    categories {
        int id PK
        int user_id FK
        int parent_id FK
        string name
        string kind
    }
    category_rules {
        int id PK
        int category_id FK
        string pattern
        int priority
    }
    budgets {
        int id PK
        int category_id FK
        numeric monthly_limit
        bool rollover
    }
    budget_alerts {
        int id PK
        int budget_id FK
        date month
        int threshold
    }
    recurring_payments {
        int id PK
        int account_id FK
        string merchant
        numeric amount
        int interval_days
        date next_due
        bool active
    }
    receipts {
        int id PK
        int account_id FK
        int transaction_id FK
        string status
        json extracted
    }
    holdings {
        int id PK
        string symbol
        numeric quantity
        numeric cost_basis
        string currency
    }
    price_quotes {
        string symbol PK
        numeric price
        string currency
    }
    exchange_rates {
        string currency PK
        numeric per_usd
    }
```

Constraints that carry business rules:

| Constraint | Rule it enforces |
|---|---|
| `transactions (user_id, fingerprint)` unique | Re-importing a statement never creates duplicates |
| `budgets (user_id, category_id)` unique | One budget per category |
| `budget_alerts (budget_id, month, threshold)` unique | Each alert (80%, 100%) is sent once per month |
| `categories (user_id, name)` unique | No two categories with the same name |
| `holdings (user_id, symbol)` unique | One position per symbol; adding it again returns 409 |
| index `transactions (user_id, date)` | Fast date-range reports |

The schema is managed by Alembic (`migrations/`). In development the app also calls `create_all`
on startup so a fresh SQLite file works with no extra step.

## Key flows

### Importing a CSV statement

```mermaid
flowchart LR
    F["CSV file"] --> D["Sniff delimiter<br/>find header row"]
    D --> CM["Map columns<br/>date · description<br/>amount or debit/credit"]
    CM --> DF["Detect date format<br/>from all rows"]
    DF --> P["Parse rows<br/>amounts to Decimal"]
    P --> FP["Fingerprint<br/>SHA-256 of account, date,<br/>amount, description, n-th"]
    FP -->|new| CAT["Categorize"]
    FP -->|seen before| DUP["Count as duplicate"]
    CAT --> DB[("transactions")]
```

The occurrence number (`n-th`) inside the fingerprint keeps two identical coffees on the same day,
while importing the same file twice still adds nothing.

### Categorization

```mermaid
flowchart TB
    T["Uncategorized transaction"] --> U{"User rule matches?<br/>highest priority first"}
    U -->|yes| Done["Category set"]
    U -->|no| K{"Built-in keyword?<br/>e.g. 'uber' → Transport"}
    K -->|yes| Done
    K -->|no| E{"AI enabled?"}
    E -->|no| Left["Stays uncategorized"]
    E -->|yes| AI["Claude, 100 per request<br/>must pick an existing category"]
    AI -->|answer| Done
    AI -->|"AIUnavailable or AIRefused"| Left
```

Rules run first because they are free, instant and predictable. The model only sees what the rules
could not place, and it may only answer with the names of the user's existing categories.

### Receipt upload (with the worker)

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant API as API
    participant DB as Database
    participant Q as Redis queue
    participant W as Worker
    participant AI as Claude API
    participant WS as WebSocket

    U->>API: POST /api/v1/receipts (file, account_id)
    API->>API: check size and type, save to uploads/
    API->>DB: insert receipt (status pending)
    API->>Q: enqueue process_receipt(id)
    API-->>U: 201 {status: "pending"}
    Q->>W: process_receipt(id)
    alt text receipt, or AI off
        W->>W: parse with patterns
    else image or PDF
        W->>AI: extract merchant, date, total, items (JSON schema)
        AI-->>W: structured JSON
    end
    W->>DB: create transaction, receipt status processed
    W->>Q: publish {type: receipt, status: processed}
    Q->>API: pub/sub message
    API->>WS: send to that user's sockets
    WS-->>U: toast on the dashboard
```

Without Redis (or with `process_now=true`) steps 4 to 9 run inside the request instead.

### Budget alerts

```mermaid
sequenceDiagram
    participant Cron as Worker cron 02:00
    participant S as services.budgets
    participant DB as Database
    participant R as Redis pub/sub
    participant API as API relay
    participant B as Browser

    Cron->>S: check_alerts(user, today)
    S->>DB: spending this month per budget, converted to base currency
    S->>DB: insert budget_alerts row for each newly crossed threshold
    S-->>Cron: new alerts only
    Cron->>R: publish ledgerly:events
    R->>API: message for user_id
    API->>B: WebSocket JSON {type: budget_alert, percent: 100, ...}
```

The unique `(budget, month, threshold)` row makes alerts idempotent: running the check again, from
the cron or from `POST /budgets/check-alerts`, never sends the same alert twice.

### Finance assistant

```mermaid
flowchart LR
    Q["Question in plain English"] --> AIQ{"AI enabled?"}
    AIQ -->|yes| C["Claude → query spec<br/>metric · category · merchant · dates"]
    AIQ -->|no| RB["Rule-based parser"]
    C -->|AIUnavailable| RB
    C -->|AIRefused| D["Declined answer<br/>no query runs"]
    C --> V["Validate spec<br/>Pydantic"]
    RB --> V
    V --> X["services.nl_query.run<br/>SQLAlchemy, scoped to the user"]
    X --> A["Answer + rows"]
```

The model never writes SQL. It fills in a small, validated spec, and Ledgerly builds the query
itself, always filtered by the current user. A question cannot read another user's data or change
anything.

## AI failure policy

```mermaid
flowchart TB
    Start["structured(prompt, schema)"] --> M1["Call main model<br/>claude-opus-5-5"]
    M1 --> R1{"Result"}
    R1 -->|valid JSON| OK["Return data"]
    R1 -->|"refusal (stop_reason)"| REF["Raise AIRefused<br/>never retried"]
    R1 -->|"408 · 409 · 429 · 5xx · 529<br/>timeout · connection error"| M2["Call fallback model<br/>claude-sonnet-5-5"]
    R1 -->|"401 · 403 · 400 · bad output<br/>no credentials"| UN["Raise AIUnavailable"]
    M2 --> R2{"Result"}
    R2 -->|valid JSON| OK
    R2 -->|refusal| REF
    R2 -->|any failure| UN
    UN --> FB["Feature uses its non-AI path<br/>rules · pattern parser · rule-based assistant"]
    REF --> DEC["Stop: receipt marked failed,<br/>assistant says it declined,<br/>transactions stay uncategorized"]
```

The fallback model and the non-AI paths cover outages and overload only. A safety refusal is a
final answer: it is not sent to another model, and the feature does not quietly produce the result
some other way. Details are in [AI features](ai.md).

## Background jobs

| Job | Schedule | What it does |
|---|---|---|
| `process_receipt(id)` | on upload | Extracts the receipt, creates the expense, publishes a `receipt` event |
| `categorize_pending` | every 30 minutes | Runs the categorization pipeline over uncategorized transactions |
| `nightly` | 02:00 daily | Posts due recurring payments, detects new subscriptions, flags anomalies, sends budget alerts |

The worker writes a health key every 30 seconds; `arq --check` reads it, and the Docker health
check uses that.

## Cross-cutting concerns

| Concern | How |
|---|---|
| Authentication | JWT access token (60 min) and refresh token (14 days); the dashboard uses the same token in an HTTP-only cookie |
| Authorization | Every query filters by `user_id`; `get_owned()` returns 404, not 403, so ids of other users leak nothing |
| Passwords | Argon2 via pwdlib |
| Money | `Decimal` end to end, `NUMERIC(14,2)` in the database, never floats |
| Currencies | Rates are stored per USD; reports, budgets, anomalies and the assistant convert each currency to the user's base currency |
| Validation | Pydantic v2 on every input; uploads are checked for size and type |
| Rate limiting | In-memory per-IP limit on `/api/` (`LEDGERLY_RATE_LIMIT_PER_MINUTE`) |
| Logging | Request id on every log line; JSON logs in production |
| Tracing | OpenTelemetry for FastAPI and SQLAlchemy when `LEDGERLY_OTEL_ENDPOINT` is set |
| Security headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy` on every response, plus an `X-Request-ID` |

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Async SQLAlchemy everywhere | One code path for API, worker and CLI | Async test setup is more involved |
| Fingerprints for imports | Idempotent re-imports with no user effort | A bank that changes its descriptions will create new rows |
| Rules before AI | Free, instant, predictable, works offline | Users with unusual merchants need a few rules |
| Query spec instead of generated SQL | The model cannot reach other users' data or write | Only the question types in the spec can be answered |
| Median/MAD anomaly score | A single huge purchase cannot hide by inflating the mean | Needs at least a few transactions per category |
| Server-rendered HTMX dashboard | No JavaScript build step, fast first paint | Less suited to a very interactive UI |
| Redis pub/sub for live events | The worker can notify sockets held by any API process | Events sent while no browser is connected are not replayed |

## Known limits

- The rate limiter keeps its counters in each process. With several API processes behind a load
  balancer, each enforces its own limit; use a Redis-backed limiter or the proxy's limiter.
- There is no semantic (vector) search over transactions. The Claude API has no embeddings
  endpoint, so this would need a second provider; search is a case-insensitive text match.
- Live events are fire-and-forget. A browser that is offline when an alert fires sees it in the
  dashboard on the next load, not as a toast.

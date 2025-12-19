# API reference

Base URL: `http://<host>:8000/api/v1`. All requests and responses are JSON unless stated otherwise.

A running server also serves interactive documentation at **`/docs`** (Swagger UI) and **`/redoc`**.
The full machine-readable schema is in [`openapi.json`](openapi.json). It is generated from the
code with `python scripts/export_openapi.py`, and `--check` fails if the file is out of date.

The examples below are real responses from a server loaded with `ledgerly seed-demo`.

## Conventions

| Topic | Rule |
|---|---|
| Authentication | `Authorization: Bearer <access_token>` on every endpoint except register, login, refresh and `/health` |
| Money | Decimal **strings** with two places, e.g. `"-24.79"`. Send amounts as strings or numbers; they are never floats internally |
| Sign | Negative amounts are spending, positive amounts are income |
| Dates | ISO 8601 (`2027-05-02`); a `month` parameter is any date inside that month |
| Currencies | ISO 4217 codes in upper case (`USD`, `EUR`) |
| Ownership | Every resource belongs to the signed-in user. Ids of other users' resources return **404**, not 403 |
| Pagination | `GET /transactions` takes `limit` (1-500, default 50) and `offset`, and returns `{items, total, limit, offset}` |
| Request id | Send `X-Request-ID` to have it echoed back and written in the logs; otherwise one is generated |

### Errors

Errors use FastAPI's format: `{"detail": "..."}`, or a list of field errors for validation.

| Status | Meaning |
|---|---|
| 401 | Missing, expired or invalid token: `{"detail": "Not signed in"}` |
| 404 | Not found, or not yours |
| 409 | Conflict: duplicate email, category name or holding symbol |
| 413 | Upload larger than `LEDGERLY_MAX_UPLOAD_MB` |
| 422 | Validation failed (see below), or an upload Ledgerly cannot read |
| 429 | Rate limit exceeded: `{"detail": "Too many requests"}` with a `Retry-After` header |

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "name"],
      "msg": "String should have at least 1 character",
      "input": "",
      "ctx": {"min_length": 1}
    }
  ]
}
```

## Quick start

```bash
BASE=http://127.0.0.1:8000/api/v1

curl -s -X POST $BASE/auth/register -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "password": "a-long-password", "base_currency": "EUR"}'

TOKEN=$(curl -s -X POST $BASE/auth/login \
  -d 'username=you@example.com&password=a-long-password' | jq -r .access_token)

curl -s $BASE/accounts -H "Authorization: Bearer $TOKEN"
```

PowerShell:

```powershell
$Base = "http://127.0.0.1:8000/api/v1"
$Login = Invoke-RestMethod -Method Post "$Base/auth/login" -Body @{ username = "you@example.com"; password = "a-long-password" }
$H = @{ Authorization = "Bearer $($Login.access_token)" }
Invoke-RestMethod "$Base/accounts" -Headers $H
```

## Authentication

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/auth/register` | `{email, password (8-128 chars), full_name?, base_currency?}` | 201 user |
| POST | `/auth/login` | **form**: `username`, `password` (OAuth2 password flow) | `{access_token, refresh_token, token_type}` |
| POST | `/auth/refresh` | `{refresh_token}` | a new token pair |
| GET | `/auth/me` | | the current user |
| PATCH | `/auth/me` | `{full_name?, base_currency?}` | the updated user |
| POST | `/auth/password` | `{current_password, new_password}` | 204 |
| DELETE | `/auth/me` | | 204, and deletes all of the user's data |

Access tokens last 60 minutes (`LEDGERLY_ACCESS_TOKEN_MINUTES`) and refresh tokens 14 days
(`LEDGERLY_REFRESH_TOKEN_DAYS`). A refresh token cannot be used as an access token.

## Accounts

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/accounts` | | accounts with their current `balance` |
| POST | `/accounts` | `{name, type?, currency?, opening_balance?}` | 201 account |
| GET | `/accounts/{id}` | | account with balance |
| PATCH | `/accounts/{id}` | `{name?, archived?}` | account |
| DELETE | `/accounts/{id}` | | 204, deletes its transactions too |

`type` is one of `checking`, `savings`, `credit`, `cash`, `investment`.

```json
[
  {
    "id": 1,
    "name": "Everyday",
    "type": "checking",
    "currency": "USD",
    "opening_balance": "2500.00",
    "archived": false,
    "balance": "12807.24"
  }
]
```

## Categories and rules

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/categories` | | the user's categories |
| POST | `/categories` | `{name, kind?: expense\|income\|transfer, color?: "#rrggbb", parent_id?}` | 201, or 409 if the name exists |
| PATCH | `/categories/{id}` | `{name?, color?}` | category |
| DELETE | `/categories/{id}` | | 204; its transactions become uncategorized |
| GET | `/rules` | | keyword rules |
| POST | `/rules` | `{category_id, pattern, priority?}` | 201 rule |
| DELETE | `/rules/{id}` | | 204 |

A rule matches when `pattern` appears at the start of a word in the description or merchant, case
insensitive, so `rent` matches `RENT MAY` but not `current`. Higher `priority` wins, then the
longer pattern. New users get a starter set of categories.

## Transactions

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/transactions` | filters below | a page of transactions, newest first |
| POST | `/transactions` | `{account_id, date, amount, description, merchant?, category_id?, notes?, tags?}` | 201 transaction |
| GET | `/transactions/{id}` | | transaction |
| PATCH | `/transactions/{id}` | any of the create fields | transaction |
| DELETE | `/transactions/{id}` | | 204 |
| GET | `/transactions/export.csv` | `start?`, `end?` | `text/csv` download |
| POST | `/transactions/auto-categorize` | | `{"categorized": n, "remaining": m}`: rules, keywords, then AI if on |
| POST | `/transactions/bulk-categorize` | `{transaction_ids: [...] (1-500), category_id}` | `{"updated": n}` |

Filters for `GET /transactions`:

| Parameter | Example | Effect |
|---|---|---|
| `account_id` | `1` | one account |
| `category_id` | `2` | one category |
| `start`, `end` | `2027-05-01` | date range, inclusive |
| `q` | `coffee` | text search in description, merchant and notes |
| `min_amount`, `max_amount` | `-100` | amount range (spending is negative) |
| `uncategorized` | `true` | only rows without a category |
| `anomalies` | `true` | only rows flagged as unusual |
| `limit`, `offset` | `50`, `100` | pagination |

```json
{
  "items": [
    {
      "id": 136,
      "account_id": 1,
      "category_id": 2,
      "date": "2026-12-24",
      "amount": "-24.79",
      "currency": "USD",
      "description": "CHIPOTLE 2231",
      "merchant": "Chipotle",
      "notes": "",
      "tags": [],
      "source": "import",
      "is_anomaly": false
    }
  ],
  "total": 137,
  "limit": 1,
  "offset": 0
}
```

`source` is `manual`, `import`, `receipt` or `recurring`. The merchant is cleaned from the
description automatically (`CHIPOTLE 2231` becomes `Chipotle`) unless you send one.

## Imports

`POST /imports/csv`, a **multipart form** with `account_id` and `file`.

```bash
curl -s -X POST $BASE/imports/csv -H "Authorization: Bearer $TOKEN" \
  -F account_id=1 -F file=@statement.csv
```

```json
{"imported": 2, "duplicates": 0, "errors": []}
```

The importer finds the header row, the delimiter (`,` `;` tab `|`), the date, description and
amount columns (or separate debit and credit columns), and the date format. Rows already imported
are counted in `duplicates` and skipped. Rows it cannot read are listed in `errors`, and the rest
are still imported. A file it cannot make sense of returns 422 with the reason.

## Budgets

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/budgets` | | budgets |
| POST | `/budgets` | `{category_id, monthly_limit, rollover?}` | 201 budget |
| PUT | `/budgets/{id}` | same as POST | budget |
| DELETE | `/budgets/{id}` | | 204 |
| GET | `/budgets/status` | `month?` | spending against each budget |
| POST | `/budgets/check-alerts` | `month?` | alerts newly crossed, also sent over the WebSocket |

With `rollover`, last month's unused amount is added to this month's limit. Spending in other
currencies is converted to the user's base currency.

```json
[
  {
    "budget_id": 1,
    "category_id": 2,
    "category": "Dining",
    "limit": "250.00",
    "spent": "185.73",
    "remaining": "64.27",
    "percent": 74.3
  }
]
```

## Recurring payments

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/recurring` | | recurring payments |
| POST | `/recurring` | `{account_id, merchant, amount, interval_days (1-366), next_due, category_id?}` | 201 |
| POST | `/recurring/detect` | | payments newly found in the history |
| POST | `/recurring/post-due` | | `{"posted": n}`: creates transactions for every payment due today or earlier |
| POST | `/recurring/{id}/toggle` | | pauses or resumes it |
| DELETE | `/recurring/{id}` | | 204 |

Detection looks for at least three charges from the same merchant with similar amounts at a
regular weekly, two-weekly, monthly, quarterly or yearly interval.

```json
{
  "id": 2,
  "account_id": 1,
  "category_id": 6,
  "merchant": "Netflix.Com",
  "amount": "-15.49",
  "interval_days": 30,
  "next_due": "2027-01-04",
  "active": true,
  "auto_detected": true
}
```

## Receipts

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/receipts` | **multipart**: `account_id`, `file`, `process_now?` | 201 receipt |
| GET | `/receipts` | | receipts, newest first |
| GET | `/receipts/{id}` | | receipt |
| POST | `/receipts/{id}/retry` | | processes a failed receipt again |

Accepted types: JPEG, PNG, WebP, GIF, PDF and plain text, up to `LEDGERLY_MAX_UPLOAD_MB`.
With the worker running, the upload returns `status: "pending"` at once and the result arrives over
the WebSocket. Without it, or with `process_now=true`, it is processed inside the request.

```json
{
  "id": 1,
  "account_id": 1,
  "transaction_id": 138,
  "filename": "r.txt",
  "status": "processed",
  "merchant": "CORNER BAKERY",
  "total": "4.10",
  "receipt_date": "2026-12-20",
  "extracted": {"merchant": "CORNER BAKERY", "date": "2026-12-20", "currency": null, "total": 4.1, "tax": null, "items": []},
  "error": "",
  "created_at": "2026-12-24T14:19:52.473201Z"
}
```

`status` is `pending`, `processed` or `failed`; on failure `error` says why.

## Investments and exchange rates

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/holdings` | | holdings |
| POST | `/holdings` | `{symbol, asset_type?: stock\|etf\|fund\|crypto\|bond, quantity, cost_basis, currency?}` | 201, or 409 if you hold the symbol already |
| DELETE | `/holdings/{id}` | | 204 |
| GET | `/portfolio` | | each holding with price, market value and gain, and totals in the base currency |
| PUT | `/prices` | `{symbol, price, currency?}` | the stored price |
| GET | `/rates` | | exchange rates |
| PUT | `/rates` | `{currency, per_usd}` | the stored rate |

Rates are stored as units per US dollar (`{"currency": "EUR", "per_usd": "0.92"}`).
`ledgerly rates refresh` downloads current rates. Amounts in a currency with no rate are reported
unconverted, and a warning is logged.

## Reports and insights

| Method | Path | Query / body | Returns |
|---|---|---|---|
| GET | `/reports/monthly` | `month?` | income, expenses, net, savings rate and spending by category |
| GET | `/reports/cashflow` | `months?` (1-36, default 12) | income, expenses and net per month |
| GET | `/reports/merchants` | `start?`, `end?`, `limit?` (1-50) | top merchants by spending (default: this month) |
| GET | `/insights/anomalies` | | unusually large transactions with their score |
| POST | `/insights/chat` | `{question}` (3-500 chars) | an answer to a plain-English question |

All report totals are in the user's base currency.

```json
{
  "month": "2026-12-01",
  "income": "4200.00",
  "expenses": "3908.64",
  "net": "291.36",
  "savings_rate": 6.9,
  "by_category": [
    {"category_id": 7, "category": "Shopping", "total": "1899.00"},
    {"category_id": 5, "category": "Rent", "total": "1350.00"},
    {"category_id": 1, "category": "Groceries", "total": "355.94"}
  ]
}
```

`POST /insights/chat` with `{"question": "how much did I spend on dining last month?"}`:

```json
{
  "answer": "You spent 298.83 on Dining between 01 Nov 2026 and 30 Nov 2026 (10 transactions).",
  "query": {"metric": "spent", "category": "Dining", "merchant": null, "start": "2026-11-01", "end": "2026-11-30"},
  "value": "298.83",
  "rows": [],
  "used_ai": false
}
```

`query` shows how the question was understood. `used_ai` says whether Claude parsed it or the
built-in parser did. Supported metrics: `spent`, `income`, `count`, `average`, `top_merchants`,
`by_category`.

## Live alerts (WebSocket)

`GET /ws/alerts?token=<access_token>` (the dashboard uses its session cookie instead). Send
`ping` to get `pong`. The server pushes JSON events:

```json
{"type": "budget_alert", "category": "Dining", "threshold": 100, "spent": "251.20", "limit": "250.00", "percent": 100.5}
{"type": "receipt", "id": 1, "status": "processed"}
```

An invalid token closes the socket with code 1008.

```python
import asyncio, json, websockets

async def main(token: str) -> None:
    async with websockets.connect(f"ws://127.0.0.1:8000/ws/alerts?token={token}") as ws:
        async for message in ws:
            print(json.loads(message))
```

## Health

`GET /health` (no authentication) checks the database and returns
`{"status": "ok", "version": "1.0.0"}`, or 503 if the database cannot be reached. Load balancers
and the Docker health check use it.

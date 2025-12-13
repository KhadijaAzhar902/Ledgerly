# Getting started

## Install

```bash
git clone <your fork> ledgerly && cd ledgerly
uv venv && uv pip install -e ".[dev]"
cp .env.example .env
```

## Try it with demo data

```bash
ledgerly seed-demo
ledgerly serve --reload
```

Open <http://127.0.0.1:8000> and sign in as `demo@ledgerly.dev` / `demo-password`.

## Use your own data

```bash
ledgerly create-user you@example.com --name "Your Name" --currency EUR
ledgerly add-account you@example.com "Main account" --currency EUR
ledgerly import you@example.com 1 ~/Downloads/statement.csv
ledgerly report you@example.com --month 2027-05
ledgerly ask you@example.com "how much did I spend on groceries last month?"
```

The CSV importer recognises most bank exports: it finds the date, description and amount (or
debit and credit) columns, works out the delimiter and the date format, and skips rows you have
already imported.

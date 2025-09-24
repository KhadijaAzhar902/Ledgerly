"""Command-line interface:  ledgerly --help"""

import asyncio
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import select

from ledgerly.db import create_all, get_sessionmaker
from ledgerly.models import Account, Budget, Category, Transaction, User
from ledgerly.schemas.auth import UserCreate
from ledgerly.services import currency, nl_query, recurring, reports
from ledgerly.services.importer import ImportFormatError, ParsedRow, import_rows, parse_csv

app = typer.Typer(help="Ledgerly: AI-powered personal finance.", no_args_is_help=True)
rates_app = typer.Typer(help="Currency exchange rates.")
app.add_typer(rates_app, name="rates")
console = Console()


async def _user(email: str) -> User:
    async with get_sessionmaker()() as session:
        user = await session.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        console.print(f"[red]No user with email {email}[/red]")
        raise typer.Exit(1)
    return user


@app.command("init-db")
def init_db() -> None:
    """Create all tables (for a quick start; production uses Alembic)."""
    asyncio.run(create_all())
    console.print("[green]Database ready.[/green]")


@app.command("create-user")
def create_user(
    email: str,
    password: Annotated[str, typer.Option(prompt=True, hide_input=True, confirmation_prompt=True)],
    name: str = "",
    currency_code: Annotated[str, typer.Option("--currency")] = "USD",
) -> None:
    """Create a user with the default categories."""
    from ledgerly.api.auth import register_user

    async def run() -> None:
        await create_all()
        async with get_sessionmaker()() as session:
            data = UserCreate(email=email, password=password, full_name=name, base_currency=currency_code)
            user = await register_user(session, data)
            console.print(f"[green]Created user {user.email} (id {user.id}).[/green]")

    asyncio.run(run())


@app.command("add-account")
def add_account(
    email: str, name: str, currency_code: Annotated[str, typer.Option("--currency")] = "USD"
) -> None:
    """Add a bank account for a user."""

    async def run() -> None:
        user = await _user(email)
        async with get_sessionmaker()() as session:
            account = Account(user_id=user.id, name=name, currency=currency_code)
            session.add(account)
            await session.commit()
            console.print(f"Account [bold]{name}[/bold] created with id {account.id}.")

    asyncio.run(run())


@app.command("import")
def import_csv(email: str, account_id: int, file: Path) -> None:
    """Import a bank statement CSV into an account."""
    try:
        rows = parse_csv(file.read_text(encoding="utf-8-sig"))
    except ImportFormatError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    async def run() -> None:
        user = await _user(email)
        async with get_sessionmaker()() as session:
            account = await session.get(Account, account_id)
            if account is None or account.user_id != user.id:
                console.print("[red]Account not found.[/red]")
                raise typer.Exit(1)
            result = await import_rows(session, user.id, account, rows)
        console.print(f"Imported {result.imported}, skipped {result.duplicates} duplicates.")

    asyncio.run(run())


@app.command()
def report(email: str, month: Annotated[str, typer.Option(help="YYYY-MM")] = "") -> None:
    """Print a monthly income and spending report."""

    async def run() -> None:
        user = await _user(email)
        when = date.fromisoformat(f"{month}-01") if month else date.today()
        async with get_sessionmaker()() as session:
            summary = await reports.monthly_summary(session, user.id, when)
        table = Table(title=f"{summary.month:%B %Y}")
        table.add_column("Category")
        table.add_column("Spent", justify="right")
        for row in summary.by_category:
            table.add_row(row.category, f"{row.total:,.2f}")
        console.print(table)
        console.print(
            f"Income [green]{summary.income:,.2f}[/green]  Spending [red]{summary.expenses:,.2f}[/red]  "
            f"Net [bold]{summary.net:,.2f}[/bold]  Savings rate {summary.savings_rate}%"
        )

    asyncio.run(run())


@app.command()
def ask(email: str, question: str) -> None:
    """Ask a question about your money in plain English."""

    async def run() -> None:
        user = await _user(email)
        async with get_sessionmaker()() as session:
            result = await nl_query.answer(session, user.id, question)
        console.print(result.answer)

    asyncio.run(run())


@app.command("detect-recurring")
def detect_recurring(email: str) -> None:
    """Find subscriptions and bills in a user's history."""

    async def run() -> None:
        user = await _user(email)
        async with get_sessionmaker()() as session:
            found = await recurring.detect_and_save(session, user.id)
        for item in found:
            console.print(
                f"{item.merchant}: {item.amount} every {item.interval_days} days, next {item.next_due}"
            )
        console.print(f"[bold]{len(found)}[/bold] new recurring payments.")

    asyncio.run(run())


@app.command("seed-demo")
def seed_demo(email: str = "demo@ledgerly.dev", password: str = "demo-password", months: int = 6) -> None:
    """Create a demo user with a few months of realistic transactions."""
    from ledgerly.api.auth import register_user

    rng = random.Random(42)

    async def run() -> None:
        await create_all()
        async with get_sessionmaker()() as session:
            user = await session.scalar(select(User).where(User.email == email))
            if user is None:
                user = await register_user(
                    session, UserCreate(email=email, password=password, full_name="Demo")
                )
            account = Account(user_id=user.id, name="Everyday", opening_balance=Decimal("2500"))
            session.add(account)
            await session.commit()
            today = date.today()
            rows: list[ParsedRow] = []
            for day in range(months * 30, -1, -1):
                d = today - timedelta(days=day)
                if d.day == 1:
                    rows.append(ParsedRow(d, "ACME CORP PAYROLL", Decimal("4200.00")))
                    rows.append(ParsedRow(d, "RENT MAIN STREET APTS", Decimal("-1350.00")))
                if d.day == 5:
                    rows.append(ParsedRow(d, "NETFLIX.COM", Decimal("-15.49")))
                    rows.append(ParsedRow(d, "SPOTIFY P1234", Decimal("-10.99")))
                if d.weekday() == 5:
                    rows.append(
                        ParsedRow(d, "WHOLE FOODS MARKET #102", Decimal(f"-{rng.uniform(60, 140):.2f}"))
                    )
                if rng.random() < 0.4:
                    place = rng.choice(["STARBUCKS #881", "UBER *TRIP", "CHIPOTLE 2231", "SHELL OIL 5521"])
                    rows.append(ParsedRow(d, place, Decimal(f"-{rng.uniform(4, 45):.2f}")))
            rows.append(ParsedRow(today - timedelta(days=3), "BEST BUY 00123 LAPTOP", Decimal("-1899.00")))
            await import_rows(session, user.id, account, rows)
            dining = await session.scalar(
                select(Category).where(Category.user_id == user.id, Category.name == "Dining")
            )
            groceries = await session.scalar(
                select(Category).where(Category.user_id == user.id, Category.name == "Groceries")
            )
            for cat, limit in ((dining, "250"), (groceries, "450")):
                if cat is not None:
                    session.add(Budget(user_id=user.id, category_id=cat.id, monthly_limit=Decimal(limit)))
            await session.commit()
            await recurring.detect_and_save(session, user.id)
        console.print(f"[green]Demo data ready.[/green] Sign in as {email} / {password}")

    asyncio.run(run())


@app.command()
def export(email: str, output: Path, year: Annotated[int, typer.Option(help="Only this year")] = 0) -> None:
    """Write a user's transactions to a CSV file."""
    import csv

    async def run() -> list[list[str]]:
        user = await _user(email)
        async with get_sessionmaker()() as session:
            query = select(Transaction).where(Transaction.user_id == user.id).order_by(Transaction.date)
            if year:
                query = query.where(Transaction.date.between(date(year, 1, 1), date(year, 12, 31)))
            return [
                [t.date.isoformat(), t.description, t.merchant, str(t.amount), t.currency]
                for t in await session.scalars(query)
            ]

    rows = asyncio.run(run())
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "description", "merchant", "amount", "currency"])
        writer.writerows(rows)
    console.print(f"Wrote {len(rows)} transactions to {output}.")


@rates_app.command("refresh")
def rates_refresh() -> None:
    """Download today's exchange rates."""

    async def run() -> None:
        async with get_sessionmaker()() as session:
            count = await currency.refresh_rates(session)
        console.print(f"Updated {count} exchange rates.")

    asyncio.run(run())


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Run the web app and API."""
    import uvicorn

    uvicorn.run("ledgerly.main:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()

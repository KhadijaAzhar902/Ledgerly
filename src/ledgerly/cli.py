"""Command-line interface:  ledgerly --help"""

import asyncio
from datetime import date
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import select

from ledgerly.db import create_all, get_sessionmaker
from ledgerly.models import Account, Transaction, User
from ledgerly.schemas.auth import UserCreate
from ledgerly.services import currency, nl_query, reports
from ledgerly.services.importer import ImportFormatError, import_rows, parse_csv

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

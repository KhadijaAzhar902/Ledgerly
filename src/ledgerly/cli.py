"""Command-line interface:  ledgerly --help"""

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from sqlalchemy import select

from ledgerly.db import create_all, get_sessionmaker
from ledgerly.models import Account, User
from ledgerly.schemas.auth import UserCreate

app = typer.Typer(help="Ledgerly: AI-powered personal finance.", no_args_is_help=True)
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


if __name__ == "__main__":
    app()

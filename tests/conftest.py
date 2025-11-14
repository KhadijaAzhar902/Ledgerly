import os
from collections.abc import AsyncIterator
from pathlib import Path

os.environ["LEDGERLY_ENVIRONMENT"] = "test"
os.environ["LEDGERLY_AI_ENABLED"] = "false"
os.environ["LEDGERLY_RATE_LIMIT_PER_MINUTE"] = "0"

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.config import get_settings
from ledgerly.db import configure_engine, get_sessionmaker
from ledgerly.models import Base


@pytest.fixture(autouse=True)
async def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setenv("LEDGERLY_UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    # Set LEDGERLY_TEST_DATABASE_URL (for example a PostgreSQL URL) to run against another database.
    external = os.environ.get("LEDGERLY_TEST_DATABASE_URL")
    url = external or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    # Some tests run the app in a second event loop (TestClient); unpooled connections can't leak across.
    engine = configure_engine(url, pooled=not external)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()
    get_settings.cache_clear()


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as s:
        yield s


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    from ledgerly.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def register_and_login(client: httpx.AsyncClient, email: str = "ana@example.com") -> dict[str, str]:
    password = "correct-horse-battery"
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def auth(client: httpx.AsyncClient) -> dict[str, str]:
    return await register_and_login(client)


@pytest.fixture
async def account_id(client: httpx.AsyncClient, auth: dict[str, str]) -> int:
    r = await client.post(
        "/api/v1/accounts", json={"name": "Checking", "opening_balance": "100.00"}, headers=auth
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


async def add_tx(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int, day: str, amount: str, desc: str
) -> dict[str, object]:
    r = await client.post(
        "/api/v1/transactions",
        json={"account_id": account_id, "date": day, "amount": amount, "description": desc},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    return dict(r.json())

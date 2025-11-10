"""Account management, security settings, live alerts, background jobs and rate refresh."""

from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.config import Settings
from ledgerly.middleware import RateLimitMiddleware
from ledgerly.services import currency
from ledgerly.services.notifications import ConnectionManager
from ledgerly.workers import tasks
from tests.conftest import add_tx, register_and_login

PASSWORD = "correct-horse-battery"


async def test_change_password(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    body = {"current_password": "wrong-password", "new_password": "brand-new-password"}
    assert (await client.post("/api/v1/auth/password", json=body, headers=auth)).status_code == 400
    body["current_password"] = PASSWORD
    assert (await client.post("/api/v1/auth/password", json=body, headers=auth)).status_code == 204
    r = await client.post(
        "/api/v1/auth/login", data={"username": "ana@example.com", "password": "brand-new-password"}
    )
    assert r.status_code == 200


async def test_delete_account_removes_data(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "-5.00", "Coffee")
    assert (await client.delete("/api/v1/auth/me", headers=auth)).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=auth)).status_code == 401
    # The email is free again, and the new account starts empty.
    again = await register_and_login(client)
    r = await client.get("/api/v1/transactions", headers=again)
    assert r.json()["total"] == 0


async def test_update_category(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    cats = {c["name"]: c["id"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}
    r = await client.patch(
        f"/api/v1/categories/{cats['Dining']}", json={"name": "Eating out", "color": "#112233"}, headers=auth
    )
    assert r.json()["name"] == "Eating out"
    r = await client.patch(f"/api/v1/categories/{cats['Rent']}", json={"name": "Eating out"}, headers=auth)
    assert r.status_code == 409


def test_production_needs_real_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production")
    Settings(environment="production", secret_key="x" * 48)


def test_rate_limit() -> None:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, per_minute=2)

    @app.get("/api/thing")
    def thing() -> dict[str, bool]:
        return {"ok": True}

    with TestClient(app) as client:
        assert [client.get("/api/thing").status_code for _ in range(3)] == [200, 200, 429]
        assert "Retry-After" in client.get("/api/thing").headers


def test_websocket_alerts() -> None:
    from ledgerly.main import app
    from ledgerly.security import create_token

    with TestClient(app) as client:
        r = client.post("/api/v1/auth/register", json={"email": "ws@example.com", "password": PASSWORD})
        token = create_token(str(r.json()["id"]))
        with client.websocket_connect(f"/ws/alerts?token={token}") as socket:
            socket.send_text("ping")
            assert socket.receive_text() == "pong"


def test_websocket_rejects_bad_token() -> None:
    from starlette.websockets import WebSocketDisconnect

    from ledgerly.main import app

    with (
        TestClient(app) as client,
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/alerts?token=nope") as socket,
    ):
        socket.receive_text()


async def test_connection_manager_drops_dead_sockets() -> None:
    class Dead:
        async def send_text(self, _: str) -> None:
            raise RuntimeError("closed")

    manager = ConnectionManager()
    manager._sockets[1].add(Dead())  # type: ignore[arg-type]
    assert await manager.send(1, {"type": "x"}) == 0
    assert manager.connected(1) == 0


async def test_nightly_job(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    for amount in ("-40", "-42", "-38", "-41", "-39", "-44", "-600"):
        await add_tx(client, auth, account_id, "2027-05-02", amount, "Whole Foods")
    stats = await tasks.nightly({})
    assert stats["anomalies"] == 1


async def test_refresh_rates(session: AsyncSession) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"base": "USD", "rates": {"EUR": 0.9, "GBP": 0.8}})

    count = await currency.refresh_rates(session, transport=httpx.MockTransport(handler))
    assert count == 2
    rates = await currency.get_rates(session)
    assert rates["EUR"] == Decimal("0.9")


async def test_worker_events_reach_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    """publish() in the worker -> Redis message -> forward() -> the user's sockets."""
    from ledgerly.services import notifications

    sent: list[tuple[int, dict[str, object]]] = []

    class Target:
        async def send(self, user_id: int, event: dict[str, object]) -> int:
            sent.append((user_id, event))
            return 1

    class FakeRedis:
        def __init__(self) -> None:
            self.published: list[tuple[str, str]] = []

        async def publish(self, channel: str, message: str) -> int:
            self.published.append((channel, message))
            return 1

    redis = FakeRedis()
    await notifications.publish(redis, 7, {"type": "budget_alert", "threshold": 80})
    await notifications.publish(None, 7, {"type": "ignored"})  # no Redis: silently skipped
    assert [c for c, _ in redis.published] == [notifications.CHANNEL]

    async def messages():  # type: ignore[no-untyped-def]
        yield {"type": "subscribe", "data": 1}
        yield {"type": "message", "data": redis.published[0][1]}
        yield {"type": "message", "data": "not json"}

    await notifications.forward(messages(), Target())  # type: ignore[arg-type]
    assert sent == [(7, {"type": "budget_alert", "threshold": 80})]


def test_tracing_off_without_endpoint() -> None:
    from ledgerly.db import get_engine
    from ledgerly.telemetry import setup_tracing

    assert setup_tracing(FastAPI(), get_engine()) is False


async def test_tracing_records_request_and_query_spans() -> None:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from ledgerly.api.live import router
    from ledgerly.db import get_engine
    from ledgerly.telemetry import setup_tracing

    exporter = InMemorySpanExporter()
    app = FastAPI()
    app.include_router(router)

    @app.get("/api/traced")
    async def traced() -> dict[str, str]:
        from sqlalchemy import text

        from ledgerly.db import get_sessionmaker

        async with get_sessionmaker()() as s:
            await s.execute(text("SELECT 1"))
        return {"ok": "yes"}

    assert setup_tracing(app, get_engine(), exporter=exporter)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/api/traced")).status_code == 200
    names = {span.name for span in exporter.get_finished_spans()}
    assert "GET /api/traced" in names
    assert any(name.startswith("SELECT") or name == "connect" for name in names)

"""Account management and security settings."""

import httpx
import pytest
from pydantic import ValidationError

from ledgerly.config import Settings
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


def test_production_needs_real_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production")
    Settings(environment="production", secret_key="x" * 48)

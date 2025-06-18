import httpx

from ledgerly.security import create_token, decode_token
from tests.conftest import register_and_login


async def test_register_login_and_me(client: httpx.AsyncClient) -> None:
    headers = await register_and_login(client)
    r = await client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["email"] == "ana@example.com"


async def test_register_seeds_default_categories(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await client.get("/api/v1/categories", headers=auth)
    names = {c["name"] for c in r.json()}
    assert {"Groceries", "Dining", "Salary", "Transfers"} <= names


async def test_duplicate_email_rejected(client: httpx.AsyncClient) -> None:
    await register_and_login(client)
    r = await client.post(
        "/api/v1/auth/register", json={"email": "ANA@example.com", "password": "another-password"}
    )
    assert r.status_code == 409


async def test_wrong_password(client: httpx.AsyncClient) -> None:
    await register_and_login(client)
    r = await client.post("/api/v1/auth/login", data={"username": "ana@example.com", "password": "nope-nope"})
    assert r.status_code == 401


async def test_short_password_rejected(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "short"})
    assert r.status_code == 422


async def test_requires_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/accounts")).status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert (await client.get("/api/v1/accounts", headers=bad)).status_code == 401


async def test_refresh_token_flow(client: httpx.AsyncClient) -> None:
    await register_and_login(client)
    r = await client.post(
        "/api/v1/auth/login", data={"username": "ana@example.com", "password": "correct-horse-battery"}
    )
    refresh = r.json()["refresh_token"]
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200
    # An access token must not work as a refresh token.
    access = r.json()["access_token"]
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": access})).status_code == 401


def test_token_round_trip() -> None:
    assert decode_token(create_token("42")) == "42"


async def test_update_profile(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await client.patch("/api/v1/auth/me", json={"full_name": "Ana", "base_currency": "EUR"}, headers=auth)
    assert r.json()["base_currency"] == "EUR"

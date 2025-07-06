import httpx

from tests.conftest import add_tx


async def _cats(client: httpx.AsyncClient, auth: dict[str, str]) -> dict[str, int]:
    return {c["name"]: c["id"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}


async def test_budget_rollover(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    cats = await _cats(client, auth)
    await client.post(
        "/api/v1/budgets",
        json={"category_id": cats["Groceries"], "monthly_limit": "300", "rollover": True},
        headers=auth,
    )
    await add_tx(client, auth, account_id, "2027-05-10", "-200.00", "Whole Foods")
    r = await client.get("/api/v1/budgets/status", params={"month": "2027-06-01"}, headers=auth)
    assert r.json()[0]["limit"] == "400.00"


async def test_duplicate_budget(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    cats = await _cats(client, auth)
    body = {"category_id": cats["Dining"], "monthly_limit": "100"}
    await client.post("/api/v1/budgets", json=body, headers=auth)
    assert (await client.post("/api/v1/budgets", json=body, headers=auth)).status_code == 409

import httpx

from tests.conftest import add_tx


async def _cats(client: httpx.AsyncClient, auth: dict[str, str]) -> dict[str, int]:
    return {c["name"]: c["id"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}


async def test_budget_status_and_alerts(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    cats = await _cats(client, auth)
    r = await client.post(
        "/api/v1/budgets", json={"category_id": cats["Dining"], "monthly_limit": "100"}, headers=auth
    )
    assert r.status_code == 201
    await add_tx(client, auth, account_id, "2027-05-03", "-85.00", "Pizza night restaurant")

    r = await client.get("/api/v1/budgets/status", params={"month": "2027-05-15"}, headers=auth)
    status = r.json()[0]
    assert status["spent"] == "85.00" and status["percent"] == 85.0

    r = await client.post("/api/v1/budgets/check-alerts", params={"month": "2027-05-15"}, headers=auth)
    assert [a["threshold"] for a in r.json()["alerts"]] == [80]
    # Alerts fire once per threshold per month.
    r = await client.post("/api/v1/budgets/check-alerts", params={"month": "2027-05-15"}, headers=auth)
    assert r.json()["alerts"] == []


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

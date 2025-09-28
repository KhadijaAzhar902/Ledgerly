from datetime import date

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


async def test_monthly_report_ignores_transfers(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "3000.00", "ACME PAYROLL")
    await add_tx(client, auth, account_id, "2027-05-02", "-1000.00", "Rent May")
    await add_tx(client, auth, account_id, "2027-05-03", "-500.00", "Transfer to savings")
    r = await client.get("/api/v1/reports/monthly", params={"month": "2027-05-20"}, headers=auth)
    data = r.json()
    assert data["income"] == "3000.00"
    assert data["expenses"] == "1000.00"
    assert data["savings_rate"] == 66.7
    assert data["by_category"][0]["category"] == "Rent"


async def test_cashflow_has_requested_months(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await client.get("/api/v1/reports/cashflow", params={"months": 3}, headers=auth)
    points = r.json()
    assert len(points) == 3
    assert points[-1]["month"] == date.today().replace(day=1).isoformat()


async def test_top_merchants(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    for amount in ("-5", "-6", "-7"):
        await add_tx(client, auth, account_id, "2027-05-02", amount, "STARBUCKS #12")
    await add_tx(client, auth, account_id, "2027-05-02", "-100", "IKEA")
    r = await client.get(
        "/api/v1/reports/merchants", params={"start": "2027-05-01", "end": "2027-05-31"}, headers=auth
    )
    assert r.json()[0] == {"merchant": "Ikea", "count": 1, "total": "100.00"}


async def test_reports_convert_to_base_currency(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    """A user with USD and EUR accounts sees every total in USD (default rate: 0.92 EUR per USD)."""
    r = await client.post("/api/v1/accounts", json={"name": "Euro", "currency": "EUR"}, headers=auth)
    eur = r.json()["id"]
    await add_tx(client, auth, account_id, "2027-05-02", "-100.00", "Whole Foods")
    await add_tx(client, auth, eur, "2027-05-03", "-92.00", "Lidl Berlin")
    await add_tx(client, auth, eur, "2027-05-04", "920.00", "ACME PAYROLL")

    data = (await client.get("/api/v1/reports/monthly", params={"month": "2027-05-20"}, headers=auth)).json()
    assert data["income"] == "1000.00"
    assert data["expenses"] == "200.00"
    assert data["by_category"] == [
        {"category_id": data["by_category"][0]["category_id"], "category": "Groceries", "total": "200.00"}
    ]

    cats = await _cats(client, auth)
    await client.post(
        "/api/v1/budgets", json={"category_id": cats["Groceries"], "monthly_limit": "400"}, headers=auth
    )
    status = (await client.get("/api/v1/budgets/status", params={"month": "2027-05-20"}, headers=auth)).json()
    assert status[0]["spent"] == "200.00"

    r = await client.post(
        "/api/v1/insights/chat",
        json={"question": "how much did I spend on groceries in May 2027?"},
        headers=auth,
    )
    assert r.json()["value"] == "200.00"

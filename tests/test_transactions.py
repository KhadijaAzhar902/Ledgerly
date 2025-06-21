import httpx

from tests.conftest import add_tx, register_and_login


async def test_account_balance(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    await add_tx(client, auth, account_id, "2027-05-02", "-25.50", "Coffee beans")
    await add_tx(client, auth, account_id, "2027-05-03", "200.00", "Refund from shop")
    r = await client.get(f"/api/v1/accounts/{account_id}", headers=auth)
    assert r.json()["balance"] == "274.50"


async def test_auto_category_from_keywords(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    tx = await add_tx(client, auth, account_id, "2027-05-02", "-12.00", "STARBUCKS #1234 SEATTLE")
    cats = {c["id"]: c["name"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}
    assert cats[tx["category_id"]] == "Dining"
    assert tx["merchant"] == "Starbucks Seattle"


async def test_user_rule_beats_builtin(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    cats = {c["name"]: c["id"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}
    await client.post(
        "/api/v1/rules", json={"category_id": cats["Shopping"], "pattern": "starbucks"}, headers=auth
    )
    tx = await add_tx(client, auth, account_id, "2027-05-02", "-30.00", "Starbucks gift cards")
    assert tx["category_id"] == cats["Shopping"]


async def test_list_filter_and_search(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "-10.00", "Lunch at Chipotle")
    await add_tx(client, auth, account_id, "2027-06-01", "-99.00", "Amazon order")
    r = await client.get("/api/v1/transactions", params={"q": "chipotle"}, headers=auth)
    assert r.json()["total"] == 1
    r = await client.get("/api/v1/transactions", params={"start": "2027-06-01"}, headers=auth)
    assert [t["description"] for t in r.json()["items"]] == ["Amazon order"]
    r = await client.get("/api/v1/transactions", params={"max_amount": "-50"}, headers=auth)
    assert r.json()["total"] == 1


async def test_update_and_delete(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    tx = await add_tx(client, auth, account_id, "2027-05-01", "-10.00", "Thing")
    r = await client.patch(
        f"/api/v1/transactions/{tx['id']}", json={"notes": "gift", "tags": ["family"]}, headers=auth
    )
    assert r.json()["tags"] == ["family"]
    assert (await client.delete(f"/api/v1/transactions/{tx['id']}", headers=auth)).status_code == 204
    assert (await client.get(f"/api/v1/transactions/{tx['id']}", headers=auth)).status_code == 404


async def test_users_cannot_see_each_other(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    tx = await add_tx(client, auth, account_id, "2027-05-01", "-10.00", "Private")
    other = await register_and_login(client, "bob@example.com")
    assert (await client.get(f"/api/v1/transactions/{tx['id']}", headers=other)).status_code == 404
    assert (await client.get(f"/api/v1/accounts/{account_id}", headers=other)).status_code == 404
    r = await client.post(
        "/api/v1/transactions",
        json={"account_id": account_id, "date": "2027-05-01", "amount": "1", "description": "x"},
        headers=other,
    )
    assert r.status_code == 404


async def test_bulk_categorize(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    a = await add_tx(client, auth, account_id, "2027-05-01", "-1.00", "zzz one")
    b = await add_tx(client, auth, account_id, "2027-05-01", "-2.00", "zzz two")
    cats = {c["name"]: c["id"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}
    r = await client.post(
        "/api/v1/transactions/bulk-categorize",
        json={"transaction_ids": [a["id"], b["id"]], "category_id": cats["Health"]},
        headers=auth,
    )
    assert r.json() == {"updated": 2}


async def test_export_csv(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "-10.00", "Lunch")
    r = await client.get("/api/v1/transactions/export.csv", headers=auth)
    assert r.status_code == 200
    assert r.text.splitlines()[1].startswith("2027-05-01,Lunch")


async def test_amount_precision_validated(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    r = await client.post(
        "/api/v1/transactions",
        json={"account_id": account_id, "date": "2027-05-01", "amount": "1.005", "description": "x"},
        headers=auth,
    )
    assert r.status_code == 422

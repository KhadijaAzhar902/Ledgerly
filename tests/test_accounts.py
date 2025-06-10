import httpx

from tests.conftest import add_tx


async def test_create_and_list(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    r = await client.post(
        "/api/v1/accounts", json={"name": "Card", "type": "credit", "currency": "EUR"}, headers=auth
    )
    assert r.status_code == 201
    names = [a["name"] for a in (await client.get("/api/v1/accounts", headers=auth)).json()]
    assert names == ["Card", "Checking"]


async def test_validation(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    for body in ({"name": ""}, {"name": "x", "currency": "euro"}, {"name": "x", "type": "piggy"}):
        assert (await client.post("/api/v1/accounts", json=body, headers=auth)).status_code == 422


async def test_archive_hides_account(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    r = await client.patch(f"/api/v1/accounts/{account_id}", json={"archived": True}, headers=auth)
    assert r.json()["archived"] is True
    assert (await client.get("/api/v1/accounts", headers=auth)).json() == []
    everything = await client.get("/api/v1/accounts", params={"include_archived": True}, headers=auth)
    assert len(everything.json()) == 1


async def test_rename(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    r = await client.patch(f"/api/v1/accounts/{account_id}", json={"name": "Main"}, headers=auth)
    assert r.json()["name"] == "Main"


async def test_delete_removes_transactions(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "-5.00", "Coffee")
    assert (await client.delete(f"/api/v1/accounts/{account_id}", headers=auth)).status_code == 204
    assert (await client.get("/api/v1/transactions", headers=auth)).json()["total"] == 0
    assert (await client.get(f"/api/v1/accounts/{account_id}", headers=auth)).status_code == 404

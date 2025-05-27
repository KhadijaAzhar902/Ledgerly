import httpx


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

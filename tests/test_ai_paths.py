"""AI code paths, with the Claude call replaced by a fake so tests stay offline and free."""

from datetime import date
from typing import Any

import httpx
import pytest

from ledgerly.ai import client as ai
from tests.conftest import add_tx


@pytest.fixture
def fake_ai(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def structured(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        text = " ".join(block.get("text", "") for block in kwargs["content"])
        if "Transactions (id, description, amount)" in text:
            ids = [int(line.split("\t")[0]) for line in text.splitlines() if "\t" in line]
            return {"results": [{"id": i, "category": "Health"} for i in ids]}
        if "Question:" in text:
            first = date.today().replace(day=1).isoformat()
            return {
                "metric": "spent",
                "category": "Health",
                "merchant": None,
                "start": first,
                "end": date.today().isoformat(),
            }
        return {}

    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "structured", structured)
    return calls


async def test_ai_categorizes_unknown_transactions(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int, fake_ai: list[dict[str, Any]]
) -> None:
    tx = await add_tx(client, auth, account_id, "2027-05-01", "-60.00", "DR SMITH ORTHO 22")
    cats = {c["id"]: c["name"] for c in (await client.get("/api/v1/categories", headers=auth)).json()}
    assert cats[tx["category_id"]] == "Health"
    assert len(fake_ai) == 1


async def test_rules_skip_the_ai(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int, fake_ai: list[dict[str, Any]]
) -> None:
    await add_tx(client, auth, account_id, "2027-05-01", "-4.00", "STARBUCKS 1")
    assert fake_ai == []


async def test_chat_uses_ai_spec(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int, fake_ai: list[dict[str, Any]]
) -> None:
    await add_tx(client, auth, account_id, date.today().isoformat(), "-30.00", "pharmacy")
    r = await client.post(
        "/api/v1/insights/chat", json={"question": "what did my health cost?"}, headers=auth
    )
    body = r.json()
    assert body["used_ai"] is True
    assert body["value"] == "30.00"


async def test_structured_reports_disabled() -> None:
    with pytest.raises(ai.AIUnavailable):
        await ai.structured(system="x", content=[{"type": "text", "text": "y"}], schema={})

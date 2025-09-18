from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ledgerly.services import recurring
from ledgerly.services.anomalies import find_anomalies, robust_z
from ledgerly.services.categorizer import Rule, match_rule
from ledgerly.services.currency import DEFAULT_RATES, UnknownCurrency, convert
from ledgerly.services.dates import add_months, month_end
from ledgerly.services.merchants import normalize_merchant
from ledgerly.services.nl_query import parse_question
from tests.conftest import add_tx

TODAY = date(2027, 7, 15)
CATS = ["Dining", "Groceries", "Rent", "Other income"]


def fake_tx(**kw: Any) -> Any:
    base = {
        "id": 0,
        "account_id": 1,
        "category_id": 1,
        "merchant": "Netflix",
        "amount": Decimal("-15.49"),
        "currency": "USD",
    }
    return SimpleNamespace(**(base | kw))


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("POS 4421 STARBUCKS #1234 SEATTLE", "Starbucks Seattle"),
        ("CARD PAYMENT NETFLIX.COM", "Netflix.Com"),
        ("AMAZON MKTPLACE PMTS", "Amazon Mktplace Pmts"),
    ],
)
def test_normalize_merchant(raw: str, clean: str) -> None:
    assert normalize_merchant(raw) == clean


def test_rule_matching_respects_word_start_and_priority() -> None:
    rules = [Rule("rent", 1), Rule("uber", 2), Rule("uber eats", 3), Rule("uber", 4, priority=5)]
    assert match_rule("RENT JUNE", rules) == 1
    assert match_rule("current account fee", rules) is None
    assert match_rule("UBER EATS LONDON", rules) == 4


def test_date_helpers() -> None:
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2027, 3, 15), -3) == date(2026, 12, 15)
    assert month_end(date(2028, 2, 3)) == date(2028, 2, 29)


def test_recurring_detection() -> None:
    start = date(2027, 1, 5)
    txs = [fake_tx(date=add_months(start, i)) for i in range(5)]
    noise = [
        fake_tx(merchant="Starbucks", date=start + timedelta(days=d), amount=Decimal("-4"))
        for d in (1, 3, 9, 30)
    ]
    found = recurring.detect(txs + noise)
    assert len(found) == 1
    assert found[0].interval_days == 30
    assert found[0].next_due == date(2027, 6, 4)


def test_recurring_rejects_varying_amounts() -> None:
    start = date(2027, 1, 1)
    txs = [
        fake_tx(date=start + timedelta(days=7 * i), amount=Decimal(-a))
        for i, a in enumerate((10, 50, 12, 90))
    ]
    assert recurring.detect(txs) == []


def test_robust_z() -> None:
    history = [10.0, 11, 9, 10, 12, 10, 300]
    assert robust_z(history, 300) > 10
    assert abs(robust_z(history, 10)) < 1


def test_find_anomalies() -> None:
    txs = [fake_tx(id=i, amount=Decimal(-a), date=TODAY) for i, a in enumerate((40, 42, 38, 41, 39, 45, 400))]
    flagged = find_anomalies(txs, threshold=3.5)
    assert [tx.id for tx, _ in flagged] == [6]


def test_currency_conversion() -> None:
    assert convert(Decimal("100"), "USD", "EUR", DEFAULT_RATES) == Decimal("92.00")
    assert convert(Decimal("92"), "EUR", "USD", DEFAULT_RATES) == Decimal("100.00")
    with pytest.raises(UnknownCurrency):
        convert(Decimal("1"), "USD", "XXX", DEFAULT_RATES)


@pytest.mark.parametrize(
    ("question", "metric", "category", "start", "end"),
    [
        (
            "How much did I spend on dining last month?",
            "spent",
            "Dining",
            date(2027, 6, 1),
            date(2027, 6, 30),
        ),
        ("how much did I earn this year", "income", None, date(2027, 1, 1), TODAY),
        ("How many grocery trips in March?", "count", None, date(2027, 3, 1), date(2027, 3, 31)),
        ("average groceries spend in May 2027", "average", "Groceries", date(2027, 5, 1), date(2027, 5, 31)),
        ("top merchants last 30 days", "top_merchants", None, TODAY - timedelta(days=29), TODAY),
        ("breakdown by category in december", "by_category", None, date(2026, 12, 1), date(2026, 12, 31)),
    ],
)
def test_parse_question(question: str, metric: str, category: str | None, start: date, end: date) -> None:
    spec = parse_question(question, TODAY, CATS)
    assert (spec.metric, spec.category, spec.start, spec.end) == (metric, category, start, end)


def test_parse_question_merchant() -> None:
    spec = parse_question("How much did I spend at starbucks this year?", TODAY, CATS)
    assert spec.merchant == "starbucks"


async def test_chat_endpoint(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    first = date.today().replace(day=1)
    await add_tx(client, auth, account_id, first.isoformat(), "-20.00", "Pizza restaurant")
    await add_tx(client, auth, account_id, first.isoformat(), "-15.50", "Cafe Nero coffee")
    r = await client.post(
        "/api/v1/insights/chat", json={"question": "How much did I spend on dining?"}, headers=auth
    )
    body = r.json()
    assert body["value"] == "35.50"
    assert body["used_ai"] is False
    assert "35.50" in body["answer"]


async def test_recurring_endpoints(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    start = date.today() - timedelta(days=150)
    for i in range(4):
        await add_tx(client, auth, account_id, add_months(start, i).isoformat(), "-9.99", "SPOTIFY P123")
    r = await client.post("/api/v1/recurring/detect", headers=auth)
    assert [p["merchant"] for p in r.json()] == ["Spotify P123"]
    r = await client.post("/api/v1/recurring/post-due", headers=auth)
    assert r.json()["posted"] >= 1


async def test_anomaly_endpoint(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    for amount in ("-40", "-42", "-38", "-41", "-39", "-44", "-600"):
        await add_tx(client, auth, account_id, "2027-05-02", amount, "Whole Foods")
    r = await client.get("/api/v1/insights/anomalies", headers=auth)
    assert [a["amount"] for a in r.json()] == ["-600.00"]
    r = await client.get("/api/v1/transactions", params={"anomalies": True}, headers=auth)
    assert r.json()["total"] == 1


async def test_portfolio(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    await client.post(
        "/api/v1/holdings", json={"symbol": "vti", "quantity": "10", "cost_basis": "2000"}, headers=auth
    )
    await client.post(
        "/api/v1/holdings", json={"symbol": "NEW", "quantity": "1", "cost_basis": "50"}, headers=auth
    )
    await client.put("/api/v1/prices", json={"symbol": "VTI", "price": "250"}, headers=auth)
    data = (await client.get("/api/v1/portfolio", headers=auth)).json()
    assert data["total_value"] == "2550.00"
    assert data["total_gain"] == "500.00"
    vti = next(h for h in data["holdings"] if h["symbol"] == "VTI")
    assert vti["gain_percent"] == 25.0

import httpx

from ledgerly.services.receipts import parse_text_receipt

RECEIPT = """CORNER BAKERY
2027-05-14 09:31
Croissant        3.20
Latte            4.10
Subtotal         7.30
Tax              0.58
TOTAL            7.88
"""


def test_parse_text_receipt() -> None:
    data = parse_text_receipt(RECEIPT)
    assert data["merchant"] == "CORNER BAKERY"
    assert data["date"] == "2027-05-14"
    assert data["total"] == 7.88


async def test_text_receipt_creates_transaction(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    files = {"file": ("bakery.txt", RECEIPT.encode(), "text/plain")}
    r = await client.post("/api/v1/receipts", data={"account_id": account_id}, files=files, headers=auth)
    assert r.status_code == 201, r.text
    receipt = r.json()
    assert receipt["status"] == "processed"
    tx = (await client.get(f"/api/v1/transactions/{receipt['transaction_id']}", headers=auth)).json()
    assert tx["amount"] == "-7.88" and tx["source"] == "receipt"


async def test_image_receipt_fails_cleanly_without_ai(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    files = {"file": ("r.png", b"\x89PNG fake", "image/png")}
    r = await client.post("/api/v1/receipts", data={"account_id": account_id}, files=files, headers=auth)
    assert r.json()["status"] == "failed"
    assert "disabled" in r.json()["error"]


async def test_rejects_unsupported_file(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    files = {"file": ("x.exe", b"MZ", "application/x-msdownload")}
    r = await client.post("/api/v1/receipts", data={"account_id": account_id}, files=files, headers=auth)
    assert r.status_code == 422


async def test_health_and_headers(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.json()["status"] == "ok"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "X-Request-ID" in r.headers
    head = await client.head("/health")  # uptime monitors often use HEAD
    assert head.status_code == 200
    assert head.content == b""


async def test_web_login_and_dashboard(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    assert (await client.get("/dashboard")).status_code == 303
    r = await client.post("/login", data={"email": "ana@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 303
    client.cookies.set("access_token", r.cookies["access_token"])
    page = await client.get("/dashboard")
    assert page.status_code == 200 and "This month" in page.text
    rows = await client.get("/transactions", params={"q": "x"}, headers={"HX-Request": "true"})
    assert "No transactions found" in rows.text
    answer = await client.post("/ask", data={"question": "how much did I spend this month?"})
    assert "You spent" in answer.text


async def test_web_bad_login(client: httpx.AsyncClient) -> None:
    r = await client.post("/login", data={"email": "nobody@example.com", "password": "whatever1"})
    assert r.status_code == 401

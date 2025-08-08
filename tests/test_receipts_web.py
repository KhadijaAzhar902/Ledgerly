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

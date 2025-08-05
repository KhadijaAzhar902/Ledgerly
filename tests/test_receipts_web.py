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

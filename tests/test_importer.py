from datetime import date
from decimal import Decimal

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerly.services.importer import ImportFormatError, detect_date_format, parse_amount, parse_csv

CSV = """Date,Description,Amount
2027-05-01,ACME PAYROLL,"4,200.00"
2027-05-02,TESCO STORES 3321,-54.10
2027-05-02,TESCO STORES 3321,-54.10
"""


def test_parse_basic_csv() -> None:
    rows = parse_csv(CSV)
    assert len(rows) == 3
    assert rows[0].amount == Decimal("4200.00")
    assert rows[1].date == date(2027, 5, 2)


def test_debit_credit_columns_and_semicolons() -> None:
    text = "Booking Date;Narrative;Debit;Credit\n31.05.2027;Rent;1.200,00;\n01.06.2027;Salary;;3.000,50\n"
    rows = parse_csv(text)
    assert [r.amount for r in rows] == [Decimal("-1200.00"), Decimal("3000.50")]
    assert rows[0].date == date(2027, 5, 31)


def test_day_first_dates_are_detected() -> None:
    assert detect_date_format(["03/04/2027", "25/04/2027"]) == "%d/%m/%Y"
    assert detect_date_format(["04/25/2027", "04/03/2027"]) == "%m/%d/%Y"


def test_missing_columns() -> None:
    with pytest.raises(ImportFormatError):
        parse_csv("Foo,Bar\n1,2\n")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("$1,234.56", "1234.56"), ("(12.00)", "-12.00"), ("-5", "-5"), ("1.234,5", "1234.5"), ("€9,99", "9.99")],
)
def test_parse_amount(raw: str, expected: str) -> None:
    assert parse_amount(raw) == Decimal(expected)


@given(st.decimals(min_value=-(10**9), max_value=10**9, places=2, allow_nan=False, allow_infinity=False))
def test_parse_amount_round_trips(value: Decimal) -> None:
    assert parse_amount(f"{value:,.2f}") == value


async def test_import_endpoint_skips_duplicates(
    client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    files = {"file": ("statement.csv", CSV.encode(), "text/csv")}
    r = await client.post("/api/v1/imports/csv", data={"account_id": account_id}, files=files, headers=auth)
    assert r.json() == {"imported": 3, "duplicates": 0, "errors": []}
    # The same file again: everything is a duplicate, including the two identical Tesco rows.
    r = await client.post("/api/v1/imports/csv", data={"account_id": account_id}, files=files, headers=auth)
    assert r.json()["imported"] == 0
    assert r.json()["duplicates"] == 3


async def test_import_bad_file(client: httpx.AsyncClient, auth: dict[str, str], account_id: int) -> None:
    files = {"file": ("x.csv", b"hello\n", "text/csv")}
    r = await client.post("/api/v1/imports/csv", data={"account_id": account_id}, files=files, headers=auth)
    assert r.status_code == 422

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerly.services.importer import parse_amount


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("$1,234.56", "1234.56"), ("(12.00)", "-12.00"), ("-5", "-5"), ("1.234,5", "1234.5"), ("€9,99", "9.99")],
)
def test_parse_amount(raw: str, expected: str) -> None:
    assert parse_amount(raw) == Decimal(expected)


@given(st.decimals(min_value=-(10**9), max_value=10**9, places=2, allow_nan=False, allow_infinity=False))
def test_parse_amount_round_trips(value: Decimal) -> None:
    assert parse_amount(f"{value:,.2f}") == value

from datetime import date
from decimal import Decimal

import pytest

from ledgerly.services.categorizer import Rule, match_rule
from ledgerly.services.currency import DEFAULT_RATES, UnknownCurrency, convert
from ledgerly.services.dates import add_months, month_end
from ledgerly.services.merchants import normalize_merchant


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


def test_currency_conversion() -> None:
    assert convert(Decimal("100"), "USD", "EUR", DEFAULT_RATES) == Decimal("92.00")
    assert convert(Decimal("92"), "EUR", "USD", DEFAULT_RATES) == Decimal("100.00")
    with pytest.raises(UnknownCurrency):
        convert(Decimal("1"), "USD", "XXX", DEFAULT_RATES)

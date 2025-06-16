import pytest

from ledgerly.services.categorizer import Rule, match_rule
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

import pytest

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

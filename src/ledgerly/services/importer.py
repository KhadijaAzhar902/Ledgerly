"""Import bank statements from CSV files with automatic column and date-format detection."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%d %b %Y",
    "%b %d, %Y",
    "%m/%d/%y",
    "%d/%m/%y",
)

_AMOUNT_JUNK = re.compile(r"[^\d.,\-()]")


class ImportFormatError(ValueError):
    """The file does not look like a bank statement we can read."""


def parse_amount(raw: str) -> Decimal | None:
    text = raw.strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = _AMOUNT_JUNK.sub("", text).strip("()")
    if "," in text and "." in text:
        # Whichever separator comes last is the decimal point.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text and len(text.split(",")[-1]) == 2:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return -abs(value) if negative else value


def detect_date_format(values: list[str]) -> str:
    samples = [v.strip() for v in values if v.strip()]
    for fmt in DATE_FORMATS:
        try:
            for value in samples:
                datetime.strptime(value, fmt)
        except ValueError:
            continue
        return fmt
    raise ImportFormatError("could not recognise the date format")

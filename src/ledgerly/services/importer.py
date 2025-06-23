"""Import bank statements from CSV files with automatic column and date-format detection."""

import re
from decimal import Decimal, InvalidOperation

_AMOUNT_JUNK = re.compile(r"[^\d.,\-()]")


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

"""Turn messy bank descriptions into clean merchant names."""

import re

_PREFIXES = re.compile(
    r"^(pos|card|debit|purchase|payment|visa|mastercard|contactless|dd|sto|direct debit)\b[\s:*-]*",
    re.IGNORECASE,
)
_NOISE = re.compile(r"[#*]?\b\d[\d\-/:.]*\b|\b[a-z]{0,3}\d{4,}\b", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_SUFFIXES = re.compile(r"\b(inc|llc|ltd|co|corp|gmbh|plc)\.?$", re.IGNORECASE)


def normalize_merchant(description: str) -> str:
    """'POS 4421 STARBUCKS #1234 SEATTLE' -> 'Starbucks Seattle'."""
    text = description.strip()
    for _ in range(3):
        stripped = _PREFIXES.sub("", text)
        if stripped == text:
            break
        text = stripped
    text = _NOISE.sub(" ", text)
    text = text.replace("*", " ").replace("_", " ")
    text = _SPACES.sub(" ", text).strip(" -.,")
    text = _SUFFIXES.sub("", text).strip(" -.,")
    return text.title() if text else description.strip().title()

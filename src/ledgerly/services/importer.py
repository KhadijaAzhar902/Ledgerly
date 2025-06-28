"""Import bank statements from CSV files with automatic column and date-format detection."""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import Account, Transaction, TransactionSource
from ledgerly.schemas.finance import ImportResult
from ledgerly.services.categorizer import categorize
from ledgerly.services.merchants import normalize_merchant

DATE_HEADERS = ("date", "transaction date", "posted date", "posting date", "booking date", "value date")
DESC_HEADERS = ("description", "details", "memo", "payee", "narrative", "name", "reference")
AMOUNT_HEADERS = ("amount", "value", "transaction amount")
DEBIT_HEADERS = ("debit", "withdrawal", "money out", "paid out")
CREDIT_HEADERS = ("credit", "deposit", "money in", "paid in")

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


@dataclass(frozen=True)
class ParsedRow:
    date: date
    description: str
    amount: Decimal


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


def _find(headers: list[str], names: tuple[str, ...]) -> int | None:
    lowered = [h.strip().lower() for h in headers]
    for name in names:
        if name in lowered:
            return lowered.index(name)
    return None


def parse_csv(text: str) -> list[ParsedRow]:
    sample = text[:4096]
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ImportFormatError("the file has no data rows")
    headers, body = rows[0], rows[1:]

    date_col = _find(headers, DATE_HEADERS)
    desc_col = _find(headers, DESC_HEADERS)
    amount_col = _find(headers, AMOUNT_HEADERS)
    debit_col = _find(headers, DEBIT_HEADERS)
    credit_col = _find(headers, CREDIT_HEADERS)
    if date_col is None or desc_col is None:
        raise ImportFormatError("need a date column and a description column")
    if amount_col is None and debit_col is None and credit_col is None:
        raise ImportFormatError("need an amount column, or debit and credit columns")

    fmt = detect_date_format([r[date_col] for r in body if len(r) > date_col])
    parsed: list[ParsedRow] = []
    for row in body:
        if len(row) <= max(date_col, desc_col):
            continue
        if amount_col is not None and len(row) > amount_col:
            amount = parse_amount(row[amount_col])
        else:
            debit = parse_amount(row[debit_col]) if debit_col is not None and len(row) > debit_col else None
            credit = (
                parse_amount(row[credit_col]) if credit_col is not None and len(row) > credit_col else None
            )
            amount = (credit or Decimal("0")) - abs(debit or Decimal("0"))
        if amount is None:
            continue
        parsed.append(
            ParsedRow(
                date=datetime.strptime(row[date_col].strip(), fmt).date(),
                description=" ".join(row[desc_col].split())[:255],
                amount=amount.quantize(Decimal("0.01")),
            )
        )
    return parsed


def fingerprint(account_id: int, row: ParsedRow, occurrence: int = 0) -> str:
    key = f"{account_id}|{row.date.isoformat()}|{row.amount}|{row.description.lower()}|{occurrence}"
    return hashlib.sha256(key.encode()).hexdigest()


async def import_rows(
    session: AsyncSession, user_id: int, account: Account, rows: list[ParsedRow]
) -> ImportResult:
    seen: Counter[tuple[date, Decimal, str]] = Counter()
    candidates: list[tuple[str, ParsedRow]] = []
    for row in rows:
        key = (row.date, row.amount, row.description.lower())
        candidates.append((fingerprint(account.id, row, seen[key]), row))
        seen[key] += 1

    existing = set(
        await session.scalars(
            select(Transaction.fingerprint).where(
                Transaction.user_id == user_id,
                Transaction.fingerprint.in_([fp for fp, _ in candidates]),
            )
        )
    )
    new = [
        Transaction(
            user_id=user_id,
            account_id=account.id,
            date=row.date,
            amount=row.amount,
            currency=account.currency,
            description=row.description,
            merchant=normalize_merchant(row.description),
            source=TransactionSource.IMPORT,
            fingerprint=fp,
            tags=[],
        )
        for fp, row in candidates
        if fp not in existing
    ]
    session.add_all(new)
    await session.flush()
    await categorize(session, user_id, new)
    await session.commit()
    return ImportResult(imported=len(new), duplicates=len(candidates) - len(new), errors=[])

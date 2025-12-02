"""Store receipt uploads, read them with Claude, and turn them into transactions."""

import asyncio
import base64
import hashlib
import logging
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.ai import client as ai
from ledgerly.ai.prompts import RECEIPT_SCHEMA, RECEIPT_SYSTEM
from ledgerly.config import get_settings
from ledgerly.models import Account, Receipt, ReceiptStatus, Transaction, TransactionSource
from ledgerly.services.categorizer import categorize
from ledgerly.services.merchants import normalize_merchant

log = logging.getLogger(__name__)

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_TYPES = IMAGE_TYPES | {"application/pdf", "text/plain"}
_TOTAL_LINE = re.compile(r"^\s*(grand total|total due|amount due|total)\b[^\d\-]*(-?[\d.,]+)", re.I | re.M)
_DATE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")


class ReceiptError(ValueError):
    pass


def save_upload(data: bytes, filename: str, content_type: str) -> Path:
    settings = get_settings()
    if content_type not in ALLOWED_TYPES:
        raise ReceiptError(f"unsupported file type {content_type}")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ReceiptError(f"file is larger than {settings.max_upload_mb} MB")
    folder = Path(settings.upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower()[:10]
    path = folder / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def parse_text_receipt(text: str) -> dict[str, Any]:
    """Offline fallback for plain-text receipts (for example from an email)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    totals = _TOTAL_LINE.findall(text)
    total = None
    if totals:
        raw = totals[-1][1].replace(",", "")
        try:
            total = float(Decimal(raw))
        except InvalidOperation:
            total = None
    found_date = _DATE.search(text)
    receipt_date = None
    if found_date:
        y, m, d = (int(g) for g in found_date.groups())
        try:
            receipt_date = date(y, m, d).isoformat()
        except ValueError:
            receipt_date = None
    return {
        "merchant": lines[0] if lines else None,
        "date": receipt_date,
        "currency": None,
        "total": total,
        "tax": None,
        "items": [],
    }


async def extract(path: Path, content_type: str) -> dict[str, Any]:
    data = await asyncio.to_thread(path.read_bytes)
    if content_type == "text/plain":
        text = data.decode("utf-8", errors="replace")
        if not ai.ai_enabled():
            return parse_text_receipt(text)
        try:
            return await _extract_with_ai({"type": "text", "text": f"Receipt text:\n{text}"})
        except ai.AIRefused:
            raise  # a refusal is final: do not work around it
        except ai.AIUnavailable as exc:
            log.info("AI unavailable, reading the text receipt with patterns: %s", exc)
            return parse_text_receipt(text)
    encoded = base64.standard_b64encode(data).decode("ascii")
    kind = "document" if content_type == "application/pdf" else "image"
    return await _extract_with_ai(
        {"type": kind, "source": {"type": "base64", "media_type": content_type, "data": encoded}}
    )


async def _extract_with_ai(block: dict[str, Any]) -> dict[str, Any]:
    content = [block, {"type": "text", "text": "Extract this receipt."}]
    return await ai.structured(system=RECEIPT_SYSTEM, content=content, schema=RECEIPT_SCHEMA)


async def process(session: AsyncSession, receipt: Receipt) -> Receipt:
    """Read the receipt and create a matching expense transaction."""
    try:
        data = await extract(Path(receipt.storage_path), receipt.content_type)
    except (ai.AIUnavailable, OSError) as exc:
        receipt.status = ReceiptStatus.FAILED
        receipt.error = str(exc)
        await session.commit()
        return receipt

    receipt.extracted = data
    receipt.merchant = data.get("merchant")
    total = data.get("total")
    receipt.total = Decimal(str(total)).quantize(Decimal("0.01")) if total is not None else None
    try:
        receipt.receipt_date = date.fromisoformat(data["date"]) if data.get("date") else None
    except ValueError:
        receipt.receipt_date = None

    if receipt.total is None:
        receipt.status = ReceiptStatus.FAILED
        receipt.error = "could not find the total on the receipt"
        await session.commit()
        return receipt

    account = await session.get(Account, receipt.account_id)
    merchant = receipt.merchant or "Receipt"
    tx = Transaction(
        user_id=receipt.user_id,
        account_id=receipt.account_id,
        date=receipt.receipt_date or date.today(),
        amount=-abs(receipt.total),
        currency=(data.get("currency") or (account.currency if account else "USD"))[:3].upper(),
        description=merchant,
        merchant=normalize_merchant(merchant),
        source=TransactionSource.RECEIPT,
        fingerprint=hashlib.sha256(f"receipt|{receipt.id}".encode()).hexdigest(),
        tags=["receipt"],
    )
    session.add(tx)
    await session.flush()
    await categorize(session, receipt.user_id, [tx])
    receipt.transaction_id = tx.id
    receipt.status = ReceiptStatus.PROCESSED
    receipt.error = ""
    await session.commit()
    return receipt

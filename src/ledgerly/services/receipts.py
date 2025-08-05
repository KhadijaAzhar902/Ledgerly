"""Store receipt uploads, read them with Claude, and turn them into transactions."""

import asyncio
import base64
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from ledgerly.ai import client as ai
from ledgerly.ai.prompts import RECEIPT_SCHEMA, RECEIPT_SYSTEM
from ledgerly.config import get_settings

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
        block: dict[str, Any] = {"type": "text", "text": f"Receipt text:\n{text}"}
    else:
        encoded = base64.standard_b64encode(data).decode("ascii")
        kind = "document" if content_type == "application/pdf" else "image"
        block = {"type": kind, "source": {"type": "base64", "media_type": content_type, "data": encoded}}
    content = [block, {"type": "text", "text": "Extract this receipt."}]
    return await ai.structured(system=RECEIPT_SYSTEM, content=content, schema=RECEIPT_SCHEMA)

"""Store receipt uploads, read them with Claude, and turn them into transactions."""

import uuid
from pathlib import Path

from ledgerly.config import get_settings

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_TYPES = IMAGE_TYPES | {"application/pdf", "text/plain"}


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

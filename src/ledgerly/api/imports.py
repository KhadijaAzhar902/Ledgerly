from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from ledgerly.config import get_settings
from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account
from ledgerly.schemas.finance import ImportResult
from ledgerly.services.importer import ImportFormatError, import_rows, parse_csv

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("/csv", response_model=ImportResult)
async def import_csv(
    user: CurrentUser,
    session: SessionDep,
    account_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
) -> ImportResult:
    account = await get_owned(session, Account, account_id, user)
    raw = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File is too large")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    try:
        rows = parse_csv(text)
    except ImportFormatError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await import_rows(session, user.id, account, rows)

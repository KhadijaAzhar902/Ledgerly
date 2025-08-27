import logging
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select

from ledgerly.config import get_settings
from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account, Receipt
from ledgerly.schemas.insights import ReceiptOut
from ledgerly.services import receipts
from ledgerly.services.notifications import manager

router = APIRouter(prefix="/receipts", tags=["receipts"])
log = logging.getLogger(__name__)


@router.post("", response_model=ReceiptOut, status_code=status.HTTP_201_CREATED)
async def upload_receipt(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    account_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
    process_now: Annotated[bool, Form()] = False,
) -> Receipt:
    await get_owned(session, Account, account_id, user)
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    content_type = file.content_type or "application/octet-stream"
    try:
        path = receipts.save_upload(data, file.filename or "receipt", content_type)
    except receipts.ReceiptError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    receipt = Receipt(
        user_id=user.id,
        account_id=account_id,
        filename=(file.filename or "receipt")[:255],
        content_type=content_type,
        storage_path=str(path),
        extracted={},
    )
    session.add(receipt)
    await session.commit()

    queue = getattr(request.app.state, "arq", None)
    if queue is not None and not process_now:
        await queue.enqueue_job("process_receipt", receipt.id)
    else:
        await receipts.process(session, receipt)
        await manager.send(user.id, {"type": "receipt", "id": receipt.id, "status": receipt.status})
    return receipt


@router.get("", response_model=list[ReceiptOut])
async def list_receipts(user: CurrentUser, session: SessionDep) -> list[Receipt]:
    rows = await session.scalars(
        select(Receipt).where(Receipt.user_id == user.id).order_by(Receipt.created_at.desc())
    )
    return list(rows)


@router.get("/{receipt_id}", response_model=ReceiptOut)
async def get_receipt(receipt_id: int, user: CurrentUser, session: SessionDep) -> Receipt:
    return await get_owned(session, Receipt, receipt_id, user)


@router.post("/{receipt_id}/retry", response_model=ReceiptOut)
async def retry_receipt(receipt_id: int, user: CurrentUser, session: SessionDep) -> Receipt:
    receipt = await get_owned(session, Receipt, receipt_id, user)
    if receipt.transaction_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This receipt already has a transaction")
    return await receipts.process(session, receipt)

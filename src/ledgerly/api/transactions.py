import csv
import hashlib
import io
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, or_, select, update

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account, Category, Transaction, TransactionSource
from ledgerly.schemas.common import Page
from ledgerly.schemas.finance import (
    BulkCategorize,
    TransactionCreate,
    TransactionOut,
    TransactionUpdate,
)
from ledgerly.services.categorizer import categorize
from ledgerly.services.merchants import normalize_merchant

router = APIRouter(prefix="/transactions", tags=["transactions"])


def filtered(
    user_id: int,
    account_id: int | None,
    category_id: int | None,
    start: date | None,
    end: date | None,
    q: str | None,
    min_amount: Decimal | None,
    max_amount: Decimal | None,
    uncategorized: bool,
    anomalies: bool,
) -> Select[Transaction]:
    query = select(Transaction).where(Transaction.user_id == user_id)
    if account_id is not None:
        query = query.where(Transaction.account_id == account_id)
    if category_id is not None:
        query = query.where(Transaction.category_id == category_id)
    if uncategorized:
        query = query.where(Transaction.category_id.is_(None))
    if anomalies:
        query = query.where(Transaction.is_anomaly.is_(True))
    if start is not None:
        query = query.where(Transaction.date >= start)
    if end is not None:
        query = query.where(Transaction.date <= end)
    if min_amount is not None:
        query = query.where(Transaction.amount >= min_amount)
    if max_amount is not None:
        query = query.where(Transaction.amount <= max_amount)
    if q:
        pattern = f"%{q.lower()}%"
        query = query.where(
            or_(
                func.lower(Transaction.description).like(pattern),
                func.lower(Transaction.merchant).like(pattern),
                func.lower(Transaction.notes).like(pattern),
            )
        )
    return query


@router.get("", response_model=Page[TransactionOut])
async def list_transactions(
    user: CurrentUser,
    session: SessionDep,
    account_id: int | None = None,
    category_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    uncategorized: bool = False,
    anomalies: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[TransactionOut]:
    query = filtered(
        user.id, account_id, category_id, start, end, q, min_amount, max_amount, uncategorized, anomalies
    )
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(
        query.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit).offset(offset)
    )
    return Page(
        items=[TransactionOut.model_validate(t) for t in rows], total=total, limit=limit, offset=offset
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
async def create_transaction(data: TransactionCreate, user: CurrentUser, session: SessionDep) -> Transaction:
    account = await get_owned(session, Account, data.account_id, user)
    if data.category_id is not None:
        await get_owned(session, Category, data.category_id, user)
    tx = Transaction(
        user_id=user.id,
        currency=account.currency,
        source=TransactionSource.MANUAL,
        fingerprint=hashlib.sha256(f"manual|{uuid.uuid4()}".encode()).hexdigest(),
        **data.model_dump(exclude={"merchant"}),
        merchant=data.merchant or normalize_merchant(data.description),
    )
    session.add(tx)
    await session.flush()
    await categorize(session, user.id, [tx])
    await session.commit()
    return tx


@router.get("/export.csv")
async def export_csv(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
) -> StreamingResponse:
    query = filtered(user.id, None, None, start, end, None, None, None, False, False)
    names = {c.id: c.name for c in await session.scalars(select(Category).where(Category.user_id == user.id))}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["date", "description", "merchant", "amount", "currency", "category", "tags", "notes"])
    for tx in await session.scalars(query.order_by(Transaction.date)):
        writer.writerow(
            [
                tx.date.isoformat(),
                tx.description,
                tx.merchant,
                tx.amount,
                tx.currency,
                names.get(tx.category_id or -1, ""),
                ";".join(tx.tags or []),
                tx.notes,
            ]
        )
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ledgerly-transactions.csv"'},
    )


@router.post("/auto-categorize")
async def auto_categorize(user: CurrentUser, session: SessionDep) -> dict[str, int]:
    pending = list(
        await session.scalars(
            select(Transaction).where(Transaction.user_id == user.id, Transaction.category_id.is_(None))
        )
    )
    done = await categorize(session, user.id, pending)
    await session.commit()
    return {"categorized": done, "remaining": len(pending) - done}


@router.post("/bulk-categorize")
async def bulk_categorize(data: BulkCategorize, user: CurrentUser, session: SessionDep) -> dict[str, int]:
    await get_owned(session, Category, data.category_id, user)
    result = await session.execute(
        update(Transaction)
        .where(Transaction.user_id == user.id, Transaction.id.in_(data.transaction_ids))
        .values(category_id=data.category_id)
    )
    await session.commit()
    return {"updated": result.rowcount or 0}  # type: ignore[attr-defined]


@router.get("/{tx_id}", response_model=TransactionOut)
async def get_transaction(tx_id: int, user: CurrentUser, session: SessionDep) -> Transaction:
    return await get_owned(session, Transaction, tx_id, user)


@router.patch("/{tx_id}", response_model=TransactionOut)
async def update_transaction(
    tx_id: int, data: TransactionUpdate, user: CurrentUser, session: SessionDep
) -> Transaction:
    tx = await get_owned(session, Transaction, tx_id, user)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("category_id") is not None:
        await get_owned(session, Category, changes["category_id"], user)
    for field, value in changes.items():
        if field in {"date", "amount", "description"} and value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field} cannot be empty")
        setattr(tx, field, value)
    await session.commit()
    return tx


@router.delete("/{tx_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transaction(tx_id: int, user: CurrentUser, session: SessionDep) -> Response:
    tx = await get_owned(session, Transaction, tx_id, user)
    await session.delete(tx)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

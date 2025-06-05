import hashlib
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import Select, func, or_, select

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account, Category, Transaction, TransactionSource
from ledgerly.schemas.common import Page
from ledgerly.schemas.finance import (
    TransactionCreate,
    TransactionOut,
)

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
) -> Select[Transaction]:
    query = select(Transaction).where(Transaction.user_id == user_id)
    if account_id is not None:
        query = query.where(Transaction.account_id == account_id)
    if category_id is not None:
        query = query.where(Transaction.category_id == category_id)
    if uncategorized:
        query = query.where(Transaction.category_id.is_(None))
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
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[TransactionOut]:
    query = filtered(user.id, account_id, category_id, start, end, q, min_amount, max_amount, uncategorized)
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
        **data.model_dump(),
    )
    session.add(tx)
    await session.commit()
    return tx

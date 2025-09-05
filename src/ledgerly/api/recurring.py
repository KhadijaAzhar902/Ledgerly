from datetime import date

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account, Category, RecurringPayment
from ledgerly.schemas.finance import RecurringCreate, RecurringOut
from ledgerly.services import recurring

router = APIRouter(prefix="/recurring", tags=["recurring"])


@router.get("", response_model=list[RecurringOut])
async def list_recurring(user: CurrentUser, session: SessionDep) -> list[RecurringPayment]:
    rows = await session.scalars(
        select(RecurringPayment)
        .where(RecurringPayment.user_id == user.id)
        .order_by(RecurringPayment.next_due)
    )
    return list(rows)


@router.post("", response_model=RecurringOut, status_code=status.HTTP_201_CREATED)
async def create_recurring(data: RecurringCreate, user: CurrentUser, session: SessionDep) -> RecurringPayment:
    await get_owned(session, Account, data.account_id, user)
    if data.category_id is not None:
        await get_owned(session, Category, data.category_id, user)
    payment = RecurringPayment(user_id=user.id, **data.model_dump())
    session.add(payment)
    await session.commit()
    return payment


@router.post("/detect", response_model=list[RecurringOut])
async def detect(user: CurrentUser, session: SessionDep) -> list[RecurringPayment]:
    return await recurring.detect_and_save(session, user.id)


@router.post("/post-due")
async def post_due(user: CurrentUser, session: SessionDep) -> dict[str, int]:
    return {"posted": await recurring.post_due(session, date.today(), user.id)}


@router.post("/{payment_id}/toggle", response_model=RecurringOut)
async def toggle(payment_id: int, user: CurrentUser, session: SessionDep) -> RecurringPayment:
    payment = await get_owned(session, RecurringPayment, payment_id, user)
    payment.active = not payment.active
    await session.commit()
    return payment


@router.delete("/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recurring(payment_id: int, user: CurrentUser, session: SessionDep) -> Response:
    payment = await get_owned(session, RecurringPayment, payment_id, user)
    await session.delete(payment)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from decimal import Decimal

from fastapi import APIRouter, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Account
from ledgerly.models import Transaction as Tx
from ledgerly.schemas.finance import AccountCreate, AccountOut, AccountUpdate, AccountWithBalance

router = APIRouter(prefix="/accounts", tags=["accounts"])


async def balance_of(session: AsyncSession, account: Account) -> Decimal:
    total = await session.scalar(
        select(func.coalesce(func.sum(Tx.amount), 0)).where(Tx.account_id == account.id)
    )
    return (Decimal(account.opening_balance) + Decimal(total or 0)).quantize(Decimal("0.01"))


@router.get("", response_model=list[AccountWithBalance])
async def list_accounts(
    user: CurrentUser, session: SessionDep, include_archived: bool = False
) -> list[AccountWithBalance]:
    query = select(Account).where(Account.user_id == user.id).order_by(Account.name)
    if not include_archived:
        query = query.where(Account.archived.is_(False))
    return [
        AccountWithBalance(**AccountOut.model_validate(a).model_dump(), balance=await balance_of(session, a))
        for a in await session.scalars(query)
    ]


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
async def create_account(data: AccountCreate, user: CurrentUser, session: SessionDep) -> Account:
    account = Account(user_id=user.id, **data.model_dump())
    session.add(account)
    await session.commit()
    return account


@router.get("/{account_id}", response_model=AccountWithBalance)
async def get_account(account_id: int, user: CurrentUser, session: SessionDep) -> AccountWithBalance:
    account = await get_owned(session, Account, account_id, user)
    return AccountWithBalance(
        **AccountOut.model_validate(account).model_dump(), balance=await balance_of(session, account)
    )


@router.patch("/{account_id}", response_model=AccountOut)
async def update_account(
    account_id: int, data: AccountUpdate, user: CurrentUser, session: SessionDep
) -> Account:
    account = await get_owned(session, Account, account_id, user)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    await session.commit()
    return account


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(account_id: int, user: CurrentUser, session: SessionDep) -> Response:
    account = await get_owned(session, Account, account_id, user)
    await session.delete(account)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

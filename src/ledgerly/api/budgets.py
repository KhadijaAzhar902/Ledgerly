from datetime import date

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Budget, Category
from ledgerly.schemas.finance import BudgetCreate, BudgetOut, BudgetStatus
from ledgerly.services.budgets import budget_status, check_alerts
from ledgerly.services.notifications import manager

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetOut])
async def list_budgets(user: CurrentUser, session: SessionDep) -> list[Budget]:
    return list(await session.scalars(select(Budget).where(Budget.user_id == user.id)))


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
async def create_budget(data: BudgetCreate, user: CurrentUser, session: SessionDep) -> Budget:
    await get_owned(session, Category, data.category_id, user)
    budget = Budget(user_id=user.id, **data.model_dump())
    session.add(budget)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This category already has a budget") from exc
    return budget


@router.put("/{budget_id}", response_model=BudgetOut)
async def update_budget(budget_id: int, data: BudgetCreate, user: CurrentUser, session: SessionDep) -> Budget:
    budget = await get_owned(session, Budget, budget_id, user)
    await get_owned(session, Category, data.category_id, user)
    for field, value in data.model_dump().items():
        setattr(budget, field, value)
    await session.commit()
    return budget


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(budget_id: int, user: CurrentUser, session: SessionDep) -> Response:
    budget = await get_owned(session, Budget, budget_id, user)
    await session.delete(budget)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/status", response_model=list[BudgetStatus])
async def status_for_month(
    user: CurrentUser, session: SessionDep, month: date | None = None
) -> list[BudgetStatus]:
    return await budget_status(session, user.id, month or date.today())


@router.post("/check-alerts")
async def run_alert_check(
    user: CurrentUser, session: SessionDep, month: date | None = None
) -> dict[str, object]:
    alerts = await check_alerts(session, user.id, month or date.today())
    for alert in alerts:
        await manager.send(user.id, alert)
    return {"alerts": alerts}

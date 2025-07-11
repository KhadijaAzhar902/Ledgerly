from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from ledgerly.deps import CurrentUser, SessionDep
from ledgerly.schemas.insights import CashflowPoint, MonthlySummary
from ledgerly.services import reports

router = APIRouter(tags=["insights"])


@router.get("/reports/monthly", response_model=MonthlySummary)
async def monthly(user: CurrentUser, session: SessionDep, month: date | None = None) -> MonthlySummary:
    return await reports.monthly_summary(session, user.id, month or date.today())


@router.get("/reports/cashflow", response_model=list[CashflowPoint])
async def cashflow(
    user: CurrentUser, session: SessionDep, months: Annotated[int, Query(ge=1, le=36)] = 12
) -> list[CashflowPoint]:
    return await reports.cashflow(session, user.id, date.today(), months)

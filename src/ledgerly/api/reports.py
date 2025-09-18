from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from ledgerly.deps import CurrentUser, SessionDep
from ledgerly.schemas.insights import AnomalyOut, CashflowPoint, ChatRequest, ChatResponse, MonthlySummary
from ledgerly.services import anomalies, nl_query, reports
from ledgerly.services.dates import month_range

router = APIRouter(tags=["insights"])


@router.get("/reports/monthly", response_model=MonthlySummary)
async def monthly(user: CurrentUser, session: SessionDep, month: date | None = None) -> MonthlySummary:
    return await reports.monthly_summary(session, user.id, month or date.today())


@router.get("/reports/cashflow", response_model=list[CashflowPoint])
async def cashflow(
    user: CurrentUser, session: SessionDep, months: Annotated[int, Query(ge=1, le=36)] = 12
) -> list[CashflowPoint]:
    return await reports.cashflow(session, user.id, date.today(), months)


@router.get("/reports/merchants")
async def merchants(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[dict[str, object]]:
    default_start, default_end = month_range(date.today())
    return await reports.top_merchants(session, user.id, start or default_start, end or default_end, limit)


@router.get("/insights/anomalies", response_model=list[AnomalyOut])
async def find_anomalies(user: CurrentUser, session: SessionDep) -> list[AnomalyOut]:
    return await anomalies.detect(session, user.id)


@router.post("/insights/chat", response_model=ChatResponse)
async def chat(data: ChatRequest, user: CurrentUser, session: SessionDep) -> ChatResponse:
    return await nl_query.answer(session, user.id, data.question)

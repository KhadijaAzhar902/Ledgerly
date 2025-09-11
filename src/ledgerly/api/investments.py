from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Holding
from ledgerly.schemas.insights import HoldingCreate, HoldingOut, PortfolioSummary, PriceUpdate, RateUpdate
from ledgerly.services import currency, investments

router = APIRouter(tags=["investments"])


@router.get("/holdings", response_model=list[HoldingOut])
async def list_holdings(user: CurrentUser, session: SessionDep) -> list[Holding]:
    return list(await session.scalars(select(Holding).where(Holding.user_id == user.id)))


@router.post("/holdings", response_model=HoldingOut, status_code=status.HTTP_201_CREATED)
async def add_holding(data: HoldingCreate, user: CurrentUser, session: SessionDep) -> Holding:
    holding = Holding(user_id=user.id, **data.model_dump() | {"symbol": data.symbol.upper()})
    session.add(holding)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already hold this symbol") from exc
    return holding


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_holding(holding_id: int, user: CurrentUser, session: SessionDep) -> Response:
    holding = await get_owned(session, Holding, holding_id, user)
    await session.delete(holding)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/portfolio", response_model=PortfolioSummary)
async def get_portfolio(user: CurrentUser, session: SessionDep) -> PortfolioSummary:
    return await investments.portfolio(session, user.id, user.base_currency)


@router.put("/prices")
async def update_price(data: PriceUpdate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    await investments.set_price(session, data.symbol, data.price, data.currency)
    return {"symbol": data.symbol.upper(), "price": str(data.price)}


@router.get("/rates")
async def list_rates(user: CurrentUser, session: SessionDep) -> dict[str, str]:
    return {k: str(v) for k, v in sorted((await currency.get_rates(session)).items())}


@router.put("/rates")
async def update_rate(data: RateUpdate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    await currency.set_rate(session, data.currency, data.per_usd)
    return {"currency": data.currency, "per_usd": str(data.per_usd)}

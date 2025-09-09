"""Portfolio valuation from holdings and the latest stored prices."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import Holding, PriceQuote
from ledgerly.schemas.insights import HoldingValuation, PortfolioSummary
from ledgerly.services.currency import convert, get_rates

CENT = Decimal("0.01")


async def set_price(session: AsyncSession, symbol: str, price: Decimal, currency: str) -> None:
    symbol = symbol.upper()
    quote = await session.get(PriceQuote, symbol)
    if quote is None:
        session.add(PriceQuote(symbol=symbol, price=price, currency=currency))
    else:
        quote.price, quote.currency = price, currency
    await session.commit()


async def portfolio(session: AsyncSession, user_id: int, base_currency: str) -> PortfolioSummary:
    holdings = list(
        await session.scalars(select(Holding).where(Holding.user_id == user_id).order_by(Holding.symbol))
    )
    quotes = {
        q.symbol: q
        for q in await session.scalars(
            select(PriceQuote).where(PriceQuote.symbol.in_([h.symbol for h in holdings]))
        )
    }
    rates = await get_rates(session)
    rows: list[HoldingValuation] = []
    total_cost = total_value = Decimal("0")
    for h in holdings:
        cost = convert(Decimal(h.cost_basis), h.currency, base_currency, rates)
        total_cost += cost
        base = {
            "id": h.id,
            "symbol": h.symbol,
            "asset_type": h.asset_type,
            "quantity": h.quantity,
            "cost_basis": h.cost_basis,
            "currency": h.currency,
        }
        quote = quotes.get(h.symbol)
        if quote is None:
            # No price yet: value the holding at cost so totals stay meaningful.
            rows.append(HoldingValuation(**base, price=None, market_value=None, gain=None, gain_percent=None))
            total_value += cost
            continue
        value = convert(Decimal(h.quantity) * Decimal(quote.price), quote.currency, base_currency, rates)
        total_value += value
        gain = value - cost
        rows.append(
            HoldingValuation(
                **base,
                price=Decimal(quote.price),
                market_value=value.quantize(CENT),
                gain=gain.quantize(CENT),
                gain_percent=round(float(gain / cost * 100), 2) if cost else None,
            )
        )
    return PortfolioSummary(
        holdings=rows,
        total_cost=total_cost.quantize(CENT),
        total_value=total_value.quantize(CENT),
        total_gain=(total_value - total_cost).quantize(CENT),
    )

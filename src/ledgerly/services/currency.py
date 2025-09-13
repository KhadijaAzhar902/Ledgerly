"""Currency conversion using rates stored in the database, with built-in defaults."""

import logging
from collections.abc import Callable
from decimal import ROUND_HALF_EVEN, Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import ExchangeRate, User

log = logging.getLogger(__name__)

Converter = Callable[[Decimal, str], Decimal]

# Units of each currency per 1 USD. Approximate; refresh with `ledgerly rates refresh`.
DEFAULT_RATES: dict[str, Decimal] = {
    "USD": Decimal("1"),
    "EUR": Decimal("0.92"),
    "GBP": Decimal("0.79"),
    "INR": Decimal("83.5"),
    "PKR": Decimal("278"),
    "JPY": Decimal("150"),
    "CAD": Decimal("1.36"),
    "AUD": Decimal("1.52"),
    "AED": Decimal("3.6725"),
    "CHF": Decimal("0.88"),
}


class UnknownCurrency(ValueError):
    pass


async def get_rates(session: AsyncSession) -> dict[str, Decimal]:
    rates = dict(DEFAULT_RATES)
    for row in await session.scalars(select(ExchangeRate)):
        rates[row.currency] = Decimal(row.per_usd)
    return rates


def convert(amount: Decimal, source: str, target: str, rates: dict[str, Decimal]) -> Decimal:
    if source == target:
        return amount
    try:
        usd = amount / rates[source]
        result = usd * rates[target]
    except KeyError as exc:
        raise UnknownCurrency(str(exc)) from exc
    return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


async def converter_for(session: AsyncSession, base: str) -> Converter:
    """Return a function that converts an amount in any currency into `base`."""
    rates = await get_rates(session)
    warned: set[str] = set()

    def to_base(amount: Decimal, currency: str) -> Decimal:
        try:
            return convert(Decimal(amount), currency or base, base, rates)
        except UnknownCurrency:
            if currency not in warned:
                warned.add(currency)
                log.warning("no exchange rate for %s; run `ledgerly rates refresh` or PUT /rates", currency)
            return Decimal(amount)

    return to_base


async def user_converter(session: AsyncSession, user_id: int) -> Converter:
    """Converter into the user's base currency, which is what every report is shown in."""
    base = await session.scalar(select(User.base_currency).where(User.id == user_id))
    return await converter_for(session, base or "USD")


async def set_rate(session: AsyncSession, currency: str, per_usd: Decimal) -> None:
    row = await session.get(ExchangeRate, currency)
    if row is None:
        session.add(ExchangeRate(currency=currency, per_usd=per_usd))
    else:
        row.per_usd = per_usd
    await session.commit()


async def refresh_rates(
    session: AsyncSession,
    url: str = "https://api.frankfurter.app/latest?from=USD",
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Download current rates from the free Frankfurter API (European Central Bank data)."""
    async with httpx.AsyncClient(timeout=10, transport=transport) as http:
        response = await http.get(url)
        response.raise_for_status()
        data = response.json()
    count = 0
    for currency, rate in data.get("rates", {}).items():
        await set_rate(session, currency, Decimal(str(rate)))
        count += 1
    return count

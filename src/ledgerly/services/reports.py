"""Monthly summaries, cash flow and top merchants."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import Category, CategoryKind, Transaction
from ledgerly.schemas.insights import CashflowPoint, CategoryTotal, MonthlySummary
from ledgerly.services.currency import user_converter
from ledgerly.services.dates import add_months, month_range, month_start

TWO_PLACES = Decimal("0.01")


def _not_transfer() -> ColumnElement[bool]:
    """Transfers between your own accounts are neither income nor spending."""
    transfer_ids = select(Category.id).where(Category.kind == CategoryKind.TRANSFER)
    return (Transaction.category_id.is_(None)) | (Transaction.category_id.not_in(transfer_ids))


async def income_and_expenses(
    session: AsyncSession, user_id: int, start: date, end: date
) -> tuple[Decimal, Decimal]:
    """Total income and spending in the user's base currency."""
    to_base = await user_converter(session, user_id)
    rows = await session.execute(
        select(
            Transaction.currency,
            func.coalesce(func.sum(case((Transaction.amount > 0, Transaction.amount), else_=0)), 0),
            func.coalesce(func.sum(case((Transaction.amount < 0, Transaction.amount), else_=0)), 0),
        )
        .where(Transaction.user_id == user_id, Transaction.date.between(start, end), _not_transfer())
        .group_by(Transaction.currency)
    )
    income = expenses = Decimal("0")
    for currency, pos, neg in rows.all():
        income += to_base(Decimal(pos), currency)
        expenses -= to_base(Decimal(neg), currency)
    return income.quantize(TWO_PLACES), expenses.quantize(TWO_PLACES)


async def spending_by_category(
    session: AsyncSession, user_id: int, start: date, end: date
) -> list[CategoryTotal]:
    to_base = await user_converter(session, user_id)
    rows = await session.execute(
        select(Transaction.category_id, Category.name, Transaction.currency, func.sum(Transaction.amount))
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.user_id == user_id,
            Transaction.amount < 0,
            Transaction.date.between(start, end),
            _not_transfer(),
        )
        .group_by(Transaction.category_id, Category.name, Transaction.currency)
    )
    totals: dict[tuple[int | None, str], Decimal] = defaultdict(Decimal)
    for cid, name, currency, total in rows.all():
        totals[(cid, name or "Uncategorized")] -= to_base(Decimal(total), currency)
    return [
        CategoryTotal(category_id=cid, category=name, total=total.quantize(TWO_PLACES))
        for (cid, name), total in sorted(totals.items(), key=lambda item: item[1], reverse=True)
    ]


async def monthly_summary(session: AsyncSession, user_id: int, month: date) -> MonthlySummary:
    start, end = month_range(month)
    income, expenses = await income_and_expenses(session, user_id, start, end)
    net = income - expenses
    rate = float(net / income * 100) if income > 0 else 0.0
    return MonthlySummary(
        month=start,
        income=income,
        expenses=expenses,
        net=net,
        savings_rate=round(rate, 1),
        by_category=await spending_by_category(session, user_id, start, end),
    )


async def cashflow(session: AsyncSession, user_id: int, today: date, months: int = 12) -> list[CashflowPoint]:
    points: list[CashflowPoint] = []
    first = month_start(today)
    for offset in range(months - 1, -1, -1):
        start, end = month_range(add_months(first, -offset))
        income, expenses = await income_and_expenses(session, user_id, start, end)
        points.append(CashflowPoint(month=start, income=income, expenses=expenses, net=income - expenses))
    return points


async def top_merchants(
    session: AsyncSession, user_id: int, start: date, end: date, limit: int = 10
) -> list[dict[str, object]]:
    to_base = await user_converter(session, user_id)
    rows = await session.execute(
        select(Transaction.merchant, Transaction.currency, func.count(), func.sum(Transaction.amount))
        .where(Transaction.user_id == user_id, Transaction.amount < 0, Transaction.date.between(start, end))
        .group_by(Transaction.merchant, Transaction.currency)
    )
    counts: dict[str, int] = defaultdict(int)
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for merchant, currency, n, total in rows.all():
        key = merchant or "Unknown"
        counts[key] += n
        totals[key] -= to_base(Decimal(total), currency)
    ranked = sorted(totals, key=lambda m: totals[m], reverse=True)[:limit]
    return [{"merchant": m, "count": counts[m], "total": str(totals[m].quantize(TWO_PLACES))} for m in ranked]

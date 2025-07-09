"""Budget progress and threshold alerts."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.config import get_settings
from ledgerly.models import Budget, BudgetAlert, Category, Transaction
from ledgerly.schemas.finance import BudgetStatus
from ledgerly.services.currency import user_converter
from ledgerly.services.dates import month_range, month_start, previous_month


async def spent_in(session: AsyncSession, user_id: int, category_id: int, start: date, end: date) -> Decimal:
    """Money spent in a category, in the user's base currency (budgets are set in it)."""
    to_base = await user_converter(session, user_id)
    rows = await session.execute(
        select(Transaction.currency, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.category_id == category_id,
            Transaction.amount < 0,
            Transaction.date.between(start, end),
        )
        .group_by(Transaction.currency)
    )
    return -sum((to_base(Decimal(total), currency) for currency, total in rows.all()), Decimal("0"))


async def budget_status(session: AsyncSession, user_id: int, month: date) -> list[BudgetStatus]:
    start, end = month_range(month)
    rows = await session.execute(
        select(Budget, Category.name)
        .join(Category, Category.id == Budget.category_id)
        .where(Budget.user_id == user_id)
        .order_by(Category.name)
    )
    result: list[BudgetStatus] = []
    for budget, name in rows.all():
        spent = await spent_in(session, user_id, budget.category_id, start, end)
        limit = Decimal(budget.monthly_limit)
        if budget.rollover:
            prev_start, prev_end = month_range(previous_month(month))
            prev_spent = await spent_in(session, user_id, budget.category_id, prev_start, prev_end)
            limit += max(Decimal("0"), limit - prev_spent)
        percent = float(spent / limit * 100) if limit else 0.0
        result.append(
            BudgetStatus(
                budget_id=budget.id,
                category_id=budget.category_id,
                category=name,
                limit=limit.quantize(Decimal("0.01")),
                spent=spent.quantize(Decimal("0.01")),
                remaining=(limit - spent).quantize(Decimal("0.01")),
                percent=round(percent, 1),
            )
        )
    return result


async def check_alerts(session: AsyncSession, user_id: int, month: date) -> list[dict[str, object]]:
    """Record and return alerts for thresholds crossed this month that have not fired yet."""
    thresholds = sorted(get_settings().budget_alert_thresholds)
    first = month_start(month)
    fired: list[dict[str, object]] = []
    for status in await budget_status(session, user_id, month):
        already = set(
            await session.scalars(
                select(BudgetAlert.threshold).where(
                    BudgetAlert.budget_id == status.budget_id, BudgetAlert.month == first
                )
            )
        )
        for threshold in thresholds:
            if status.percent >= threshold and threshold not in already:
                session.add(BudgetAlert(budget_id=status.budget_id, month=first, threshold=threshold))
                fired.append(
                    {
                        "type": "budget_alert",
                        "category": status.category,
                        "threshold": threshold,
                        "spent": str(status.spent),
                        "limit": str(status.limit),
                        "percent": status.percent,
                    }
                )
    await session.commit()
    return fired

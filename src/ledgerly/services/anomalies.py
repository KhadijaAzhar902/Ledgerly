"""Flag spending that is unusually large for its category, using a robust z-score."""

import statistics
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.config import get_settings
from ledgerly.models import Category, Transaction
from ledgerly.schemas.insights import AnomalyOut
from ledgerly.services.currency import Converter, user_converter

MIN_HISTORY = 6


def robust_z(history: Sequence[float], value: float) -> float:
    """Modified z-score (Iglewicz and Hoaglin): 0.6745 * (x - median) / MAD."""
    median = statistics.median(history)
    mad = statistics.median([abs(x - median) for x in history])
    if mad == 0:
        mean_dev = statistics.fmean([abs(x - median) for x in history])
        if mean_dev == 0:
            return 0.0 if value == median else float("inf")
        return (value - median) / (1.253314 * mean_dev)
    return 0.6745 * (value - median) / mad


def _identity(amount: Decimal, currency: str) -> Decimal:
    return amount


def find_anomalies(
    transactions: Sequence[Transaction], threshold: float, to_base: Converter = _identity
) -> list[tuple[Transaction, float]]:
    """Score each expense against its category, comparing amounts in one currency."""
    by_category: dict[int | None, list[Transaction]] = defaultdict(list)
    for tx in transactions:
        if tx.amount < 0:
            by_category[tx.category_id].append(tx)
    flagged: list[tuple[Transaction, float]] = []
    for txs in by_category.values():
        if len(txs) < MIN_HISTORY:
            continue
        amounts = [abs(float(to_base(Decimal(t.amount), t.currency))) for t in txs]
        for tx, amount in zip(txs, amounts, strict=True):
            score = robust_z(amounts, amount)
            if score >= threshold:
                flagged.append((tx, score))
    return sorted(flagged, key=lambda pair: pair[1], reverse=True)


async def detect(session: AsyncSession, user_id: int) -> list[AnomalyOut]:
    txs = list(await session.scalars(select(Transaction).where(Transaction.user_id == user_id)))
    names = {c.id: c.name for c in await session.scalars(select(Category).where(Category.user_id == user_id))}
    to_base = await user_converter(session, user_id)
    flagged = find_anomalies(txs, get_settings().anomaly_z_threshold, to_base)
    flagged_ids = {tx.id for tx, _ in flagged}
    for tx in txs:
        tx.is_anomaly = tx.id in flagged_ids
    await session.commit()
    return [
        AnomalyOut(
            transaction_id=tx.id,
            date=tx.date,
            description=tx.description,
            amount=Decimal(tx.amount),
            category=names.get(tx.category_id or -1, "Uncategorized"),
            score=round(min(score, 999.0), 2),
        )
        for tx, score in flagged
    ]

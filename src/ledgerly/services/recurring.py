"""Find subscriptions and bills in transaction history, and post them when they fall due."""

import hashlib
import itertools
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import RecurringPayment, Transaction, TransactionSource

# Typical billing cycles (days) and how far an actual gap may drift from them.
CYCLES = {7: 1, 14: 2, 30: 3, 91: 6, 365: 10}
MIN_OCCURRENCES = 3
MAX_AMOUNT_SPREAD = 0.15


@dataclass(frozen=True)
class Detected:
    merchant: str
    account_id: int
    category_id: int | None
    amount: Decimal
    interval_days: int
    last_date: date

    @property
    def next_due(self) -> date:
        return self.last_date + timedelta(days=self.interval_days)


def _cycle_for(gaps: list[int]) -> int | None:
    median_gap = statistics.median(gaps)
    for cycle, tolerance in CYCLES.items():
        if abs(median_gap - cycle) <= tolerance and all(abs(g - cycle) <= tolerance * 2 for g in gaps):
            return cycle
    return None


def detect(transactions: Sequence[Transaction]) -> list[Detected]:
    groups: dict[tuple[str, int], list[Transaction]] = defaultdict(list)
    for tx in transactions:
        if tx.amount < 0 and tx.merchant:
            groups[(tx.merchant.lower(), tx.account_id)].append(tx)

    found: list[Detected] = []
    for txs in groups.values():
        if len(txs) < MIN_OCCURRENCES:
            continue
        txs = sorted(txs, key=lambda t: t.date)
        gaps = [(b.date - a.date).days for a, b in itertools.pairwise(txs)]
        cycle = _cycle_for(gaps)
        if cycle is None:
            continue
        amounts = [abs(float(t.amount)) for t in txs]
        mean = statistics.fmean(amounts)
        if mean == 0 or statistics.pstdev(amounts) / mean > MAX_AMOUNT_SPREAD:
            continue
        last = txs[-1]
        found.append(
            Detected(
                merchant=last.merchant,
                account_id=last.account_id,
                category_id=last.category_id,
                amount=last.amount,
                interval_days=cycle,
                last_date=last.date,
            )
        )
    return found


async def detect_and_save(session: AsyncSession, user_id: int) -> list[RecurringPayment]:
    txs = list(await session.scalars(select(Transaction).where(Transaction.user_id == user_id)))
    known = {
        r.merchant.lower()
        for r in await session.scalars(select(RecurringPayment).where(RecurringPayment.user_id == user_id))
    }
    created: list[RecurringPayment] = []
    for item in detect(txs):
        if item.merchant.lower() in known:
            continue
        payment = RecurringPayment(
            user_id=user_id,
            account_id=item.account_id,
            category_id=item.category_id,
            merchant=item.merchant,
            amount=item.amount,
            interval_days=item.interval_days,
            next_due=item.next_due,
            auto_detected=True,
        )
        session.add(payment)
        created.append(payment)
    await session.commit()
    return created


async def post_due(session: AsyncSession, today: date, user_id: int | None = None) -> int:
    """Create transactions for every active recurring payment due on or before `today`."""
    query = select(RecurringPayment).where(
        RecurringPayment.active.is_(True), RecurringPayment.next_due <= today
    )
    if user_id is not None:
        query = query.where(RecurringPayment.user_id == user_id)
    posted = 0
    for payment in await session.scalars(query):
        while payment.next_due <= today:
            key = f"recurring|{payment.id}|{payment.next_due.isoformat()}"
            session.add(
                Transaction(
                    user_id=payment.user_id,
                    account_id=payment.account_id,
                    category_id=payment.category_id,
                    date=payment.next_due,
                    amount=payment.amount,
                    description=f"{payment.merchant} (scheduled)",
                    merchant=payment.merchant,
                    source=TransactionSource.RECURRING,
                    fingerprint=hashlib.sha256(key.encode()).hexdigest(),
                    tags=["recurring"],
                )
            )
            payment.next_due += timedelta(days=payment.interval_days)
            posted += 1
    await session.commit()
    return posted

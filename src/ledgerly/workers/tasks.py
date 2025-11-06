"""Background jobs, run with:  arq ledgerly.workers.tasks.WorkerSettings"""

import logging
from datetime import date
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select

from ledgerly.config import get_settings
from ledgerly.db import get_sessionmaker
from ledgerly.models import Receipt, Transaction, User
from ledgerly.services import anomalies, budgets, receipts, recurring
from ledgerly.services.categorizer import categorize
from ledgerly.services.notifications import publish

log = logging.getLogger(__name__)


async def process_receipt(ctx: dict[str, Any], receipt_id: int) -> str:
    async with get_sessionmaker()() as session:
        receipt = await session.get(Receipt, receipt_id)
        if receipt is None:
            return "missing"
        await receipts.process(session, receipt)
        await publish(
            ctx.get("redis"), receipt.user_id, {"type": "receipt", "id": receipt.id, "status": receipt.status}
        )
        return str(receipt.status)


async def categorize_pending(ctx: dict[str, Any]) -> int:
    total = 0
    async with get_sessionmaker()() as session:
        for user_id in await session.scalars(select(User.id)):
            pending = list(
                await session.scalars(
                    select(Transaction).where(
                        Transaction.user_id == user_id, Transaction.category_id.is_(None)
                    )
                )
            )
            total += await categorize(session, user_id, pending)
        await session.commit()
    return total


async def nightly(ctx: dict[str, Any]) -> dict[str, int]:
    """Post due recurring payments, find new subscriptions, flag anomalies, check budgets."""
    today = date.today()
    stats = {"posted": 0, "detected": 0, "anomalies": 0, "alerts": 0}
    async with get_sessionmaker()() as session:
        stats["posted"] = await recurring.post_due(session, today)
        for user_id in list(await session.scalars(select(User.id))):
            stats["detected"] += len(await recurring.detect_and_save(session, user_id))
            stats["anomalies"] += len(await anomalies.detect(session, user_id))
            alerts = await budgets.check_alerts(session, user_id, today)
            for alert in alerts:
                await publish(ctx.get("redis"), user_id, alert)
            stats["alerts"] += len(alerts)
    log.info("nightly run: %s", stats)
    return stats


class WorkerSettings:
    functions = [process_receipt, categorize_pending, nightly]
    cron_jobs = [cron(nightly, hour=2, minute=0), cron(categorize_pending, minute={0, 30})]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10
    health_check_interval = 30  # `arq --check` reads this key (used by the Docker health check)

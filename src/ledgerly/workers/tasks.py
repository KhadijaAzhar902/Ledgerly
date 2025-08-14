"""Background jobs, run with:  arq ledgerly.workers.tasks.WorkerSettings"""

from typing import Any

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select

from ledgerly.config import get_settings
from ledgerly.db import get_sessionmaker
from ledgerly.models import Receipt, Transaction, User
from ledgerly.services import receipts
from ledgerly.services.categorizer import categorize


async def process_receipt(ctx: dict[str, Any], receipt_id: int) -> str:
    async with get_sessionmaker()() as session:
        receipt = await session.get(Receipt, receipt_id)
        if receipt is None:
            return "missing"
        await receipts.process(session, receipt)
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


class WorkerSettings:
    functions = [process_receipt, categorize_pending]
    cron_jobs = [cron(categorize_pending, minute={0, 30})]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10

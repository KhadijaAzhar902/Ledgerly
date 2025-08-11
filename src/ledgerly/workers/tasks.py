"""Background jobs, run with:  arq ledgerly.workers.tasks.WorkerSettings"""

from typing import Any

from arq.connections import RedisSettings

from ledgerly.config import get_settings
from ledgerly.db import get_sessionmaker
from ledgerly.models import Receipt
from ledgerly.services import receipts


async def process_receipt(ctx: dict[str, Any], receipt_id: int) -> str:
    async with get_sessionmaker()() as session:
        receipt = await session.get(Receipt, receipt_id)
        if receipt is None:
            return "missing"
        await receipts.process(session, receipt)
        return str(receipt.status)


class WorkerSettings:
    functions = [process_receipt]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10

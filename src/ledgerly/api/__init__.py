from fastapi import APIRouter

from ledgerly.api import (
    accounts,
    auth,
    budgets,
    categories,
    imports,
    investments,
    live,
    receipts,
    recurring,
    reports,
    transactions,
)

api_router = APIRouter(prefix="/api/v1")
for module in (
    auth,
    accounts,
    categories,
    transactions,
    imports,
    budgets,
    recurring,
    receipts,
    investments,
    reports,
):
    api_router.include_router(module.router)

__all__ = ["api_router", "live"]

from fastapi import APIRouter

from ledgerly.api import (
    accounts,
    auth,
    categories,
    imports,
    live,
    transactions,
)

api_router = APIRouter(prefix="/api/v1")
for module in (
    auth,
    accounts,
    categories,
    transactions,
    imports,
):
    api_router.include_router(module.router)

__all__ = ["api_router", "live"]

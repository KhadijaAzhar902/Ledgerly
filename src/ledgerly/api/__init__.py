from fastapi import APIRouter

from ledgerly.api import (
    accounts,
    auth,
    live,
)

api_router = APIRouter(prefix="/api/v1")
for module in (
    auth,
    accounts,
):
    api_router.include_router(module.router)

__all__ = ["api_router", "live"]

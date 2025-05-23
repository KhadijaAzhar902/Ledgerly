"""FastAPI application factory.  Run with:  uvicorn ledgerly.main:app --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ledgerly import __version__
from ledgerly.api import api_router, live
from ledgerly.config import get_settings
from ledgerly.db import create_all, get_engine
from ledgerly.logging_config import setup_logging
from ledgerly.middleware import RequestContextMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.environment == "development":
        await create_all()
    yield
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(json_logs=settings.environment == "production")
    app = FastAPI(
        title="Ledgerly API",
        version=__version__,
        description="Personal finance with AI receipt reading, auto-categorization and a finance assistant.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_router)
    app.include_router(live.router)
    return app


app = create_app()

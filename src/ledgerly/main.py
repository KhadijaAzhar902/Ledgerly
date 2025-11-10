"""FastAPI application factory.  Run with:  uvicorn ledgerly.main:app --reload"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from ledgerly import __version__
from ledgerly.api import api_router, live
from ledgerly.config import get_settings
from ledgerly.db import create_all, get_engine
from ledgerly.logging_config import setup_logging
from ledgerly.middleware import RateLimitMiddleware, RequestContextMiddleware
from ledgerly.services.notifications import relay
from ledgerly.telemetry import setup_tracing
from ledgerly.web.routes import router as web_router

log = logging.getLogger(__name__)


async def _connect_queue() -> object | None:
    """Use the ARQ worker queue when Redis is reachable; otherwise work runs inline."""
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        return await create_pool(RedisSettings.from_dsn(get_settings().redis_url), retry=0)
    except Exception as exc:  # Redis down or not installed: fall back to inline processing
        log.info("background queue unavailable (%s); processing inline", exc)
        return None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.environment == "development":
        await create_all()  # production uses `alembic upgrade head`
    app.state.arq = await _connect_queue() if settings.environment != "test" else None
    relay_task = asyncio.create_task(relay(app.state.arq)) if app.state.arq is not None else None
    yield
    if relay_task is not None:
        relay_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await relay_task
    if app.state.arq is not None:
        await app.state.arq.aclose()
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
    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_router)
    app.include_router(live.router)
    app.include_router(web_router)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "web" / "static"), name="static")
    setup_tracing(app, get_engine())
    return app


app = create_app()

"""FastAPI application factory.  Run with:  uvicorn ledgerly.main:app --reload"""

from fastapi import FastAPI

from ledgerly import __version__
from ledgerly.api import live


def create_app() -> FastAPI:
    app = FastAPI(
        title="Ledgerly API",
        version=__version__,
        description="Personal finance with AI receipt reading, auto-categorization and a finance assistant.",
    )
    app.include_router(live.router)
    return app


app = create_app()

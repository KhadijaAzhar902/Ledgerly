from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from ledgerly import __version__
from ledgerly.deps import SessionDep

router = APIRouter()


@router.get("/health", tags=["system"])
async def health(session: SessionDep) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:  # report any database failure as unhealthy
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    return {"status": "ok", "version": __version__}

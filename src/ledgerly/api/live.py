from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status
from sqlalchemy import text

from ledgerly import __version__
from ledgerly.db import get_sessionmaker
from ledgerly.deps import SessionDep, user_from_token
from ledgerly.services.notifications import manager

router = APIRouter()


@router.get("/health", tags=["system"])
@router.head("/health", include_in_schema=False)  # uptime monitors often send HEAD
async def health(session: SessionDep) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:  # report any database failure as unhealthy
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    return {"status": "ok", "version": __version__}


@router.websocket("/ws/alerts")
async def alerts_socket(socket: WebSocket) -> None:
    """Live budget alerts and receipt updates. Pass the access token as ?token=..."""
    token = socket.query_params.get("token") or socket.cookies.get("access_token")
    async with get_sessionmaker()() as session:
        try:
            user = await user_from_token(session, token)
        except HTTPException:
            await socket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.connect(user.id, socket)
    try:
        while True:
            if await socket.receive_text() == "ping":
                await socket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(user.id, socket)

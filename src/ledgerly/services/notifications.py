"""Push live events (budget alerts, finished receipts) to a user's open WebSockets.

Events raised inside the API process go straight to `manager`. Events raised in the ARQ worker
(a separate process) are published to a Redis channel; the API relays them to the sockets.
"""

import json
import logging
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any, Protocol

from fastapi import WebSocket

log = logging.getLogger(__name__)

CHANNEL = "ledgerly:events"


class ConnectionManager:
    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: int, socket: WebSocket) -> None:
        await socket.accept()
        self._sockets[user_id].add(socket)

    def disconnect(self, user_id: int, socket: WebSocket) -> None:
        self._sockets[user_id].discard(socket)
        if not self._sockets[user_id]:
            del self._sockets[user_id]

    def connected(self, user_id: int) -> int:
        return len(self._sockets.get(user_id, ()))

    async def send(self, user_id: int, event: dict[str, Any]) -> int:
        message = json.dumps(event, default=str)
        dead: list[WebSocket] = []
        sent = 0
        for socket in list(self._sockets.get(user_id, ())):
            try:
                await socket.send_text(message)
                sent += 1
            except Exception:  # a closed socket raises different errors per server
                dead.append(socket)
        for socket in dead:
            self.disconnect(user_id, socket)
        return sent


manager = ConnectionManager()


class Publisher(Protocol):
    async def publish(self, channel: str, message: str) -> Any: ...


async def publish(redis: Publisher | None, user_id: int, event: dict[str, Any]) -> None:
    """Send an event from the worker to the API processes. No-op without Redis."""
    if redis is None:
        return
    await redis.publish(CHANNEL, json.dumps({"user_id": user_id, "event": event}, default=str))


async def forward(messages: AsyncIterator[dict[str, Any]], target: ConnectionManager) -> None:
    """Deliver relayed events to local sockets, skipping anything malformed."""
    async for message in messages:
        if message.get("type") != "message":
            continue
        try:
            data = json.loads(message["data"])
            await target.send(int(data["user_id"]), dict(data["event"]))
        except (ValueError, KeyError, TypeError) as exc:
            log.warning("dropping malformed event: %s", exc)


async def relay(redis: Any) -> None:
    """Run in the API process for as long as it lives: Redis channel -> WebSockets."""
    pubsub = redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    try:
        await forward(pubsub.listen(), manager)
    finally:
        await pubsub.aclose()

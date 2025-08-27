"""Push live events (budget alerts, finished receipts) to a user's open WebSockets."""

import json
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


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

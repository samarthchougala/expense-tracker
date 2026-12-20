import asyncio
import json

from fastapi import WebSocket


class Hub:
    """Keeps track of open WebSocket clients and pushes change events to all of them."""

    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.loop = asyncio.get_running_loop()
        self.clients.add(ws)
        await self.broadcast({"type": "presence", "count": len(self.clients)})

    async def disconnect(self, ws: WebSocket):
        self.clients.discard(ws)
        await self.broadcast({"type": "presence", "count": len(self.clients)})

    async def broadcast(self, message: dict):
        data = json.dumps(message)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def notify(self, entity: str, action: str):
        """Called from normal (sync) route code to announce a change to every viewer."""
        if self.loop is None or self.loop.is_closed():
            return
        message = {"type": "change", "entity": entity, "action": action}
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(message), self.loop)
        except RuntimeError:
            pass


hub = Hub()

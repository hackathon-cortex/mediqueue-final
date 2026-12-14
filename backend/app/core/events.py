"""Event bus for inter-module communication and Redis pub/sub WebSocket fan-out."""

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger("hms.events")

EventHandler = Callable[[str, dict[str, Any]], Awaitable[None]]


class EventBus:
    """In-process + Redis pub/sub event bus."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: EventHandler) -> None:
        """Register an async handler for an internal domain event."""
        self._handlers[event_name].append(handler)

    async def publish(
        self,
        event_name: str,
        payload: dict[str, Any],
        *,
        ws_channel: str | None = None,
    ) -> None:
        """Emit an event to local handlers and optionally publish to a Redis pub/sub channel."""
        for handler in self._handlers.get(event_name, []):
            try:
                await handler(event_name, payload)
            except Exception:
                logger.exception("Error in local event handler for %s", event_name)

        if ws_channel:
            await self.publish_ws(ws_channel, {"event": event_name, "data": payload})

    async def publish_ws(self, channel: str, message: dict[str, Any]) -> None:
        """Publish a real-time message to Redis pub/sub without failing if Redis is offline."""
        try:
            client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            try:
                await client.publish(channel, json.dumps(message, default=str))
            finally:
                await client.aclose()
        except Exception as exc:
            logger.debug("Redis publish skipped for channel %s: %s", channel, exc)
            await LocalWebSocketHub.broadcast(channel, message)


class LocalWebSocketHub:
    """In-memory WebSocket hub fallback and direct broadcaster for single-node/dev mode."""

    _connections: dict[str, set[Any]] = defaultdict(set)
    _lock = asyncio.Lock()

    @classmethod
    async def connect(cls, channel: str, websocket: Any) -> None:
        await websocket.accept()
        async with cls._lock:
            cls._connections[channel].add(websocket)

    @classmethod
    async def disconnect(cls, channel: str, websocket: Any) -> None:
        async with cls._lock:
            cls._connections[channel].discard(websocket)

    @classmethod
    async def broadcast(cls, channel: str, message: dict[str, Any]) -> None:
        text = json.dumps(message, default=str)
        async with cls._lock:
            targets = list(cls._connections.get(channel, set()))
        for ws in targets:
            try:
                await ws.send_text(text)
            except Exception:
                await cls.disconnect(channel, ws)


event_bus = EventBus()

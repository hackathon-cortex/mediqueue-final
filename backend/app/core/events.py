"""Event bus for inter-module communication and Redis pub/sub WebSocket fan-out."""

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect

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
            client = aioredis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=0.15,
                socket_timeout=0.15,
            )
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


async def stream_channel_to_websocket(channel: str, websocket: WebSocket) -> None:
    """Register websocket on LocalWebSocketHub and forward Redis pub/sub messages when available."""
    await LocalWebSocketHub.connect(channel, websocket)
    pubsub_task: asyncio.Task[None] | None = None

    async def _redis_forwarder() -> None:
        client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(channel)
            async for msg in pubsub.listen():
                if msg.get("type") == "message" and msg.get("data"):
                    await websocket.send_text(str(msg["data"]))
        finally:
            with suppress(Exception):
                await pubsub.unsubscribe(channel)
                await client.aclose()

    try:
        try:
            probe = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await asyncio.wait_for(probe.ping(), timeout=0.3)
            await probe.aclose()
            pubsub_task = asyncio.create_task(_redis_forwarder())
        except Exception:
            pubsub_task = None

        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if pubsub_task is not None:
            pubsub_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await pubsub_task
        await LocalWebSocketHub.disconnect(channel, websocket)


event_bus = EventBus()

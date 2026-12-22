"""Event bus for inter-module communication and Redis pub/sub WebSocket fan-out."""

import asyncio
import json
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import settings

if TYPE_CHECKING:
    from app.core.deps import CurrentUser

logger = logging.getLogger("hms.events")

EventHandler = Callable[[str, dict[str, Any]], Awaitable[None]]

_PATIENT_QUEUE_ITEM_KEYS = (
    "visit_id",
    "doctor_id",
    "token_display",
    "position",
    "estimated_wait_minutes",
    "status",
    "wait_started_at",
)


def _filter_ws_message(
    channel: str,
    message: dict[str, Any],
    user: "CurrentUser | None",
) -> dict[str, Any] | None:
    """Filter WebSocket payload per recipient role and ownership scope."""
    if user is None:
        return message

    if channel == "ws:queue":
        data = message.get("data", {})
        if not isinstance(data, dict):
            return message

        if user.role == "doctor" and user.staff_id:
            if data.get("doctor_id") and str(data.get("doctor_id")) != str(user.staff_id):
                return None

        if user.role == "patient":
            if user.patient_id is None:
                return None
            items = data.get("items", [])
            if not isinstance(items, list):
                return None
            patient_id_str = str(user.patient_id)
            filtered_items = [
                {k: item.get(k) for k in _PATIENT_QUEUE_ITEM_KEYS}
                for item in items
                if isinstance(item, dict) and str(item.get("patient_id")) == patient_id_str
            ]
            if not filtered_items:
                return None
            filtered_data = {k: v for k, v in data.items() if k != "items"}
            filtered_data["items"] = filtered_items
            return {**message, "data": filtered_data}

    return message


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

    _connections: dict[str, dict[Any, "CurrentUser | None"]] = defaultdict(dict)
    _lock = asyncio.Lock()

    @classmethod
    async def connect(
        cls,
        channel: str,
        websocket: Any,
        user: "CurrentUser | None" = None,
    ) -> bool:
        async with cls._lock:
            if user is not None:
                active_for_user = sum(
                    1
                    for chan_conns in cls._connections.values()
                    for connected_user in chan_conns.values()
                    if connected_user is not None and connected_user.id == user.id
                )
                if active_for_user >= max(1, int(settings.WS_MAX_CONNECTIONS_PER_USER)):
                    await websocket.close(code=4429)
                    return False
            await websocket.accept()
            cls._connections[channel][websocket] = user
            return True

    @classmethod
    async def disconnect(cls, channel: str, websocket: Any) -> None:
        async with cls._lock:
            cls._connections[channel].pop(websocket, None)

    @classmethod
    async def broadcast(cls, channel: str, message: dict[str, Any]) -> None:
        async with cls._lock:
            targets = list(cls._connections.get(channel, {}).items())
        for ws, user in targets:
            filtered = _filter_ws_message(channel, message, user)
            if filtered is None:
                continue
            text = json.dumps(filtered, default=str)
            try:
                await ws.send_text(text)
            except Exception:
                await cls.disconnect(channel, ws)


async def stream_channel_to_websocket(
    channel: str,
    websocket: WebSocket,
    *,
    user: "CurrentUser | None" = None,
    initial_payload_fn: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
) -> None:
    """Register websocket on LocalWebSocketHub and forward Redis pub/sub messages with heartbeat."""
    connected = await LocalWebSocketHub.connect(channel, websocket, user=user)
    if not connected:
        return
    pubsub_task: asyncio.Task[None] | None = None
    heartbeat_task: asyncio.Task[None] | None = None

    async def _redis_forwarder() -> None:
        client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(channel)
            async for msg in pubsub.listen():
                if msg.get("type") == "message" and msg.get("data"):
                    raw_data = str(msg["data"])
                    if user is not None:
                        parsed: Any = None
                        with suppress(Exception):
                            parsed = json.loads(raw_data)
                        if isinstance(parsed, dict):
                            filtered = _filter_ws_message(channel, parsed, user)
                            if filtered is None:
                                continue
                            await websocket.send_text(json.dumps(filtered, default=str))
                            continue
                    await websocket.send_text(raw_data)
        finally:
            with suppress(Exception):
                await pubsub.unsubscribe(channel)
                await client.aclose()

    async def _heartbeat_loop() -> None:
        from app.core.deps import is_ws_user_still_valid

        interval = max(1, int(settings.WS_HEARTBEAT_SECONDS))
        while True:
            await asyncio.sleep(interval)
            if user is not None:
                if user.ws_token_exp is not None and int(time.time()) >= user.ws_token_exp:
                    with suppress(Exception):
                        await websocket.close(code=4401)
                    break
                if not await is_ws_user_still_valid(user.id):
                    with suppress(Exception):
                        await websocket.close(code=4401)
                    break
            await websocket.send_text(
                json.dumps(
                    {
                        "event": "heartbeat",
                        "type": "ping",
                        "ts": datetime.now(timezone.utc).isoformat(),
                    }
                )
            )

    try:
        if initial_payload_fn is not None:
            try:
                initial_payload = await initial_payload_fn()
                if initial_payload is not None:
                    filtered_init = _filter_ws_message(channel, initial_payload, user)
                    if filtered_init is not None:
                        await websocket.send_text(json.dumps(filtered_init, default=str))
            except WebSocketDisconnect:
                return
            except Exception:
                logger.exception("Error sending initial payload on channel %s", channel)

        try:
            probe = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await asyncio.wait_for(probe.ping(), timeout=0.3)
            await probe.aclose()
            pubsub_task = asyncio.create_task(_redis_forwarder())
        except Exception:
            pubsub_task = None

        heartbeat_task = asyncio.create_task(_heartbeat_loop())

        while True:
            raw_in = await websocket.receive_text()
            stripped = raw_in.strip()
            is_ping = stripped.lower() == "ping"
            if not is_ping and stripped.startswith("{"):
                with suppress(Exception):
                    parsed_in = json.loads(stripped)
                    if isinstance(parsed_in, dict) and (
                        parsed_in.get("type") == "ping" or parsed_in.get("event") == "ping"
                    ):
                        is_ping = True
            if is_ping:
                await websocket.send_text(
                    json.dumps({"event": "heartbeat", "type": "pong"})
                )
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        for task in (pubsub_task, heartbeat_task):
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task
        await LocalWebSocketHub.disconnect(channel, websocket)


event_bus = EventBus()

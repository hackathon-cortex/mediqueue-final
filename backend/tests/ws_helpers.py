"""In-process async ASGI WebSocket test helper running on the active pytest event loop."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Scope
from starlette.websockets import WebSocketDisconnect


class AsyncWebSocketSession:
    """Async WebSocket client driving an ASGI app directly without a second event loop."""

    def __init__(
        self,
        app: ASGIApp,
        path: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        parsed = urlsplit(path)
        raw_headers: list[tuple[bytes, bytes]] = [
            (b"host", b"testserver"),
        ]
        for k, v in (headers or {}).items():
            raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

        self._scope: Scope = {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "scheme": "ws",
            "path": parsed.path or "/",
            "raw_path": (parsed.path or "/").encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "root_path": "",
            "headers": raw_headers,
            "client": ("127.0.0.1", 0),
            "server": ("testserver", 80),
            "subprotocols": [],
        }
        self._app = app
        self._to_app: asyncio.Queue[Message] = asyncio.Queue()
        self._from_app: asyncio.Queue[Message] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._closed = False

    async def _receive(self) -> Message:
        return await self._to_app.get()

    async def _send(self, message: Message) -> None:
        await self._from_app.put(message)

    async def connect(self, timeout: float = 5.0) -> None:
        self._task = asyncio.create_task(self._app(self._scope, self._receive, self._send))
        await self._to_app.put({"type": "websocket.connect"})
        msg = await asyncio.wait_for(self._from_app.get(), timeout=timeout)
        if msg["type"] == "websocket.close":
            self._closed = True
            await self._await_app_task()
            raise WebSocketDisconnect(code=int(msg.get("code", 1000)), reason=msg.get("reason"))
        if msg["type"] != "websocket.accept":
            raise RuntimeError(f"Unexpected ASGI WebSocket handshake message: {msg!r}")

    async def _await_app_task(self, timeout: float = 5.0) -> None:
        if self._task is None:
            return
        try:
            await asyncio.wait_for(self._task, timeout=timeout)
        except TimeoutError:
            self._task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self._task

    async def send_text(self, text: str) -> None:
        await self._to_app.put({"type": "websocket.receive", "text": text})

    async def send_json(self, data: Any) -> None:
        await self.send_text(json.dumps(data))

    async def receive_text(self, timeout: float = 5.0) -> str:
        msg = await asyncio.wait_for(self._from_app.get(), timeout=timeout)
        if msg["type"] == "websocket.close":
            self._closed = True
            raise WebSocketDisconnect(code=int(msg.get("code", 1000)), reason=msg.get("reason"))
        if msg["type"] != "websocket.send":
            raise RuntimeError(f"Unexpected ASGI WebSocket message: {msg!r}")
        if "text" in msg and msg["text"] is not None:
            return str(msg["text"])
        return bytes(msg["bytes"]).decode("utf-8")

    async def receive_json(self, timeout: float = 5.0) -> Any:
        return json.loads(await self.receive_text(timeout=timeout))

    async def close(self, code: int = 1000) -> None:
        if not self._closed:
            self._closed = True
            await self._to_app.put({"type": "websocket.disconnect", "code": code})
        await self._await_app_task()


@asynccontextmanager
async def asgi_ws_connect(
    app: ASGIApp,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> AsyncIterator[AsyncWebSocketSession]:
    """Open and cleanly close an ASGI WebSocket session on the active event loop."""
    session = AsyncWebSocketSession(app, path, headers=headers)
    await session.connect(timeout=timeout)
    try:
        yield session
    finally:
        await session.close()

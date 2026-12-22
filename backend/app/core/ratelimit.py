"""Redis-backed sliding-window rate limiter and single-use WebSocket ticket store."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from collections import defaultdict, deque

import redis.asyncio as aioredis
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger("hms.ratelimit")

_IN_MEMORY_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_LOCAL_WS_TICKETS: dict[str, tuple[str, int, float]] = {}
_LOCAL_USER_ACTIVE_CACHE: dict[str, tuple[bool, float]] = {}

_redis_client: aioredis.Redis | None = None


def _get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=0.3,
            socket_timeout=0.5,
        )
    return _redis_client


def clear_in_memory_rate_limits() -> None:
    """Clear in-memory rate-limit buckets, WS tickets, and active-status caches (tests)."""
    _IN_MEMORY_BUCKETS.clear()
    _LOCAL_WS_TICKETS.clear()
    _LOCAL_USER_ACTIVE_CACHE.clear()


def _enforce_in_memory(bucket_key: str, *, max_hits: int, window_seconds: int) -> None:
    now_ts = time.monotonic()
    q = _IN_MEMORY_BUCKETS[bucket_key]
    cutoff = now_ts - window_seconds
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= max_hits:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded; please retry later",
        )
    q.append(now_ts)


async def enforce_rate_limit(
    bucket_key: str,
    *,
    max_hits: int,
    window_seconds: int,
    fail_closed: bool = False,
) -> None:
    """Enforce a Redis sliding-window rate limit, with fail-closed auth behavior in production."""
    now_sec = time.time()
    cutoff = now_sec - window_seconds
    redis_key = f"ratelimit:{bucket_key}"
    member = f"{now_sec:.6f}:{secrets.token_hex(6)}"

    try:
        r = _get_redis()
        async with r.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(redis_key, "-inf", cutoff)
            pipe.zcard(redis_key)
            pipe.zadd(redis_key, {member: now_sec})
            pipe.expire(redis_key, window_seconds + 5)
            results = await asyncio.wait_for(pipe.execute(), timeout=0.6)
        current_count = int(results[1])
        if current_count >= max_hits:
            await r.zrem(redis_key, member)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded; please retry later",
            )
        return
    except HTTPException:
        raise
    except Exception as exc:
        if settings.APP_ENV.strip().lower() == "production":
            if fail_closed:
                logger.error("Redis rate limiter unavailable in production (fail-closed): %s", exc)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Authentication service temporarily unavailable",
                ) from exc
            logger.warning("Redis rate limiter unavailable in production (fail-open): %s", exc)
            return
        _enforce_in_memory(bucket_key, max_hits=max_hits, window_seconds=window_seconds)


async def issue_ws_ticket(*, user_id: uuid.UUID, token_exp: int) -> str:
    """Issue a short-lived (30s) single-use WebSocket connection ticket."""
    ticket = secrets.token_urlsafe(32)
    ttl = max(5, int(settings.WS_TICKET_TTL_SECONDS))
    payload = json.dumps({"user_id": str(user_id), "token_exp": int(token_exp)})
    try:
        r = _get_redis()
        await asyncio.wait_for(r.set(f"ws_ticket:{ticket}", payload, ex=ttl), timeout=0.5)
        return ticket
    except Exception as exc:
        if settings.APP_ENV.strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="WebSocket ticket store unavailable",
            ) from exc
        _LOCAL_WS_TICKETS[ticket] = (str(user_id), int(token_exp), time.monotonic() + ttl)
        return ticket


async def consume_ws_ticket(ticket: str) -> tuple[uuid.UUID, int] | None:
    """Redeem and delete a single-use WebSocket ticket; return (user_id, token_exp) or None."""
    if not ticket:
        return None
    redis_key = f"ws_ticket:{ticket}"
    try:
        r = _get_redis()
        raw = await asyncio.wait_for(r.getdel(redis_key), timeout=0.5)
        if raw:
            data = json.loads(raw)
            return uuid.UUID(str(data["user_id"])), int(data["token_exp"])
        return None
    except Exception:
        entry = _LOCAL_WS_TICKETS.pop(ticket, None)
        if entry is None:
            return None
        uid_str, token_exp, expires_mono = entry
        if time.monotonic() > expires_mono:
            return None
        return uuid.UUID(uid_str), token_exp


async def set_cached_ws_user_active(user_id: uuid.UUID, is_active: bool, ttl_seconds: int = 20) -> None:
    """Cache active user status briefly for WebSocket heartbeat re-validation."""
    key = f"ws_active:{user_id}"
    val = "1" if is_active else "0"
    _LOCAL_USER_ACTIVE_CACHE[str(user_id)] = (is_active, time.monotonic() + ttl_seconds)
    try:
        r = _get_redis()
        await asyncio.wait_for(r.set(key, val, ex=ttl_seconds), timeout=0.3)
    except Exception:
        pass


async def get_cached_ws_user_active(user_id: uuid.UUID) -> bool | None:
    """Return cached active status for user_id, or None on cache miss."""
    try:
        r = _get_redis()
        raw = await asyncio.wait_for(r.get(f"ws_active:{user_id}"), timeout=0.3)
        if raw is not None:
            return raw == "1"
    except Exception:
        pass
    local = _LOCAL_USER_ACTIVE_CACHE.get(str(user_id))
    if local is not None:
        active, exp_mono = local
        if time.monotonic() <= exp_mono:
            return active
        _LOCAL_USER_ACTIVE_CACHE.pop(str(user_id), None)
    return None


async def invalidate_ws_user_cache(user_id: uuid.UUID) -> None:
    """Invalidate cached active status upon logout, password change, or deactivation."""
    _LOCAL_USER_ACTIVE_CACHE.pop(str(user_id), None)
    try:
        r = _get_redis()
        await asyncio.wait_for(r.delete(f"ws_active:{user_id}"), timeout=0.3)
    except Exception:
        pass

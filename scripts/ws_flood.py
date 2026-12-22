"""Verification script for BUG-001: hold N=200 WS connections open and benchmark REST p50/p95."""

import argparse
import asyncio
import statistics
import time

import httpx
import websockets


async def run_flood(base_http: str, base_ws: str, count: int, username: str, password: str) -> None:
    async with httpx.AsyncClient(base_url=base_http, timeout=10.0) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "username": username, "password": password},
        )
        login.raise_for_status()
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        sockets = []
        try:
            for _ in range(count):
                ws = await websockets.connect(
                    f"{base_ws.rstrip('/')}/ws/queue",
                    additional_headers=headers,
                )
                sockets.append(ws)

            latencies_ms: list[float] = []
            failures = 0
            for _ in range(40):
                t0 = time.perf_counter()
                res = await client.get("/api/v1/patients?q=aaa", headers=headers)
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                if res.status_code >= 500:
                    failures += 1

            latencies_ms.sort()
            p50 = statistics.median(latencies_ms)
            p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
            print(f"Open WS={len(sockets)} | 5xx={failures} | p50={p50:.1f}ms | p95={p95:.1f}ms")
            if failures > 0 or p95 >= 200.0:
                raise SystemExit(1)
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets), return_exceptions=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", default="http://127.0.0.1:8000")
    parser.add_argument("--ws", default="ws://127.0.0.1:8000")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--username", default="admin@roshanhospital.in")
    parser.add_argument("--password", default="Roshan@2026")
    args = parser.parse_args()
    asyncio.run(run_flood(args.http, args.ws, args.count, args.username, args.password))

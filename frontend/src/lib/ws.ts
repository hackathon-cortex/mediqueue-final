"use client";

import { useEffect, useRef, useState } from "react";

export type WsStatus = "connecting" | "open" | "closed";

interface UseWebSocketOptions<T = unknown> {
  enabled?: boolean;
  onMessage?: (payload: T) => void;
}

export function useWebSocket<T = unknown>(
  channelPath: string,
  options: UseWebSocketOptions<T> = {}
) {
  const { enabled = true, onMessage } = options;
  const [status, setStatus] = useState<WsStatus>("closed");
  const [lastMessage, setLastMessage] = useState<T | null>(null);
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    if (!enabled || typeof window === "undefined") {
      setStatus("closed");
      return;
    }

    const wsBase =
      process.env.NEXT_PUBLIC_WS_BASE_URL ?? "ws://localhost:8000";
    const url = `${wsBase.replace(/\/$/, "")}${channelPath}`;

    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      setStatus("connecting");
      socket = new WebSocket(url);

      socket.onopen = () => {
        attempt = 0;
        setStatus("open");
      };

      socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as T;
          setLastMessage(parsed);
          onMessageRef.current?.(parsed);
        } catch {
          setLastMessage(event.data as T);
          onMessageRef.current?.(event.data as T);
        }
      };

      socket.onclose = () => {
        setStatus("closed");
        if (!unmounted) {
          const delayMs = Math.min(1000 * 2 ** attempt, 15000);
          attempt += 1;
          reconnectTimer = setTimeout(connect, delayMs);
        }
      };

      socket.onerror = () => {
        socket?.close();
      };
    };

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [channelPath, enabled]);

  return { status, lastMessage };
}

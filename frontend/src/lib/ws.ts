"use client";

import { useEffect, useRef, useState } from "react";

import {
  apiClient,
  getStoredTokens,
  notifyAuthExpired,
  refreshAccessToken,
  setStoredTokens
} from "./api";

export type WsStatus = "connecting" | "open" | "closed";

interface UseWebSocketOptions<T = unknown> {
  enabled?: boolean;
  onMessage?: (payload: T) => void;
  onReconnect?: () => void;
}

const HEARTBEAT_INTERVAL_MS = 20_000;
const HEARTBEAT_TIMEOUT_MS = 45_000;

export function useWebSocket<T = unknown>(
  channelPath: string,
  options: UseWebSocketOptions<T> = {}
) {
  const { enabled = true, onMessage, onReconnect } = options;
  const [status, setStatus] = useState<WsStatus>("closed");
  const [lastMessage, setLastMessage] = useState<T | null>(null);
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;
  const onReconnectRef = useRef(onReconnect);
  onReconnectRef.current = onReconnect;
  const hadConnectedRef = useRef(false);

  useEffect(() => {
    if (!enabled || typeof window === "undefined") {
      hadConnectedRef.current = false;
      setStatus("closed");
      return;
    }

    const wsBase =
      process.env.NEXT_PUBLIC_WS_BASE_URL ?? "ws://localhost:8000";

    const fetchTicketUrl = async (): Promise<string | null> => {
      const tokens = getStoredTokens();
      if (!tokens?.accessToken) {
        return null;
      }
      try {
        const { data, response } = await apiClient.POST("/api/v1/ws/ticket");
        if (!data || !response.ok) {
          if (response.status === 401) {
            setStoredTokens(null);
            notifyAuthExpired();
          }
          return null;
        }
        const rawUrl = `${wsBase.replace(/\/$/, "")}${channelPath}`;
        const separator = rawUrl.includes("?") ? "&" : "?";
        return `${rawUrl}${separator}ticket=${encodeURIComponent(data.ticket)}`;
      } catch {
        return null;
      }
    };

    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingInterval: ReturnType<typeof setInterval> | null = null;
    let watchdogTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    let unmounted = false;
    let refreshedAfter4401 = false;

    const clearHeartbeatTimers = () => {
      if (pingInterval) {
        clearInterval(pingInterval);
        pingInterval = null;
      }
      if (watchdogTimer) {
        clearTimeout(watchdogTimer);
        watchdogTimer = null;
      }
    };

    const resetWatchdog = () => {
      if (watchdogTimer) clearTimeout(watchdogTimer);
      watchdogTimer = setTimeout(() => {
        socket?.close();
      }, HEARTBEAT_TIMEOUT_MS);
    };

    const connect = async () => {
      if (unmounted) return;
      setStatus("connecting");
      const targetUrl = await fetchTicketUrl();
      if (unmounted) return;
      if (!targetUrl) {
        setStatus("closed");
        const tokens = getStoredTokens();
        if (tokens?.accessToken) {
          const delayMs = Math.min(1000 * 2 ** attempt, 15000);
          attempt += 1;
          reconnectTimer = setTimeout(() => {
            void connect();
          }, delayMs);
        }
        return;
      }
      socket = new WebSocket(targetUrl);

      socket.onopen = () => {
        const isReconnect = hadConnectedRef.current || attempt > 0;
        hadConnectedRef.current = true;
        attempt = 0;
        refreshedAfter4401 = false;
        setStatus("open");
        resetWatchdog();
        pingInterval = setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) {
            socket.send("ping");
          }
        }, HEARTBEAT_INTERVAL_MS);
        if (isReconnect) {
          onReconnectRef.current?.();
        }
      };

      socket.onmessage = (event) => {
        resetWatchdog();
        const raw = event.data;
        if (raw === "pong" || raw === "heartbeat") {
          return;
        }
        try {
          const parsed = JSON.parse(raw) as T & { event?: string };
          if (
            parsed &&
            typeof parsed === "object" &&
            parsed.event === "heartbeat"
          ) {
            return;
          }
          setLastMessage(parsed);
          onMessageRef.current?.(parsed);
        } catch {
          setLastMessage(raw as T);
          onMessageRef.current?.(raw as T);
        }
      };

      socket.onclose = async (event) => {
        clearHeartbeatTimers();
        setStatus("closed");
        if (unmounted) return;

        if (event.code === 4403) {
          return;
        }

        if (event.code === 4401) {
          if (!refreshedAfter4401) {
            refreshedAfter4401 = true;
            const newToken = await refreshAccessToken();
            if (unmounted) return;
            if (newToken) {
              void connect();
              return;
            }
          }
          setStoredTokens(null);
          notifyAuthExpired();
          return;
        }

        const delayMs = Math.min(1000 * 2 ** attempt, 15000);
        attempt += 1;
        reconnectTimer = setTimeout(() => {
          void connect();
        }, delayMs);
      };

      socket.onerror = () => {
        socket?.close();
      };
    };

    void connect();

    return () => {
      unmounted = true;
      hadConnectedRef.current = false;
      clearHeartbeatTimers();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [channelPath, enabled]);

  return { status, lastMessage };
}

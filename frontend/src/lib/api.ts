import createClient from "openapi-fetch";

import { BRAND } from "@/config/brand";
import type { paths } from "./api.schema";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

const TOKEN_STORAGE_KEY = BRAND.storageKeys.tokens;

export interface StoredTokens {
  accessToken: string;
  refreshToken: string;
}

export function getStoredTokens(): StoredTokens | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(TOKEN_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as StoredTokens;
  } catch {
    return null;
  }
}

export function setStoredTokens(tokens: StoredTokens | null): void {
  if (typeof window === "undefined") return;
  if (!tokens) {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(tokens));
}

type AuthExpiredListener = () => void;
const authExpiredListeners = new Set<AuthExpiredListener>();

export function subscribeAuthExpired(cb: AuthExpiredListener): () => void {
  authExpiredListeners.add(cb);
  return () => {
    authExpiredListeners.delete(cb);
  };
}

export function notifyAuthExpired(): void {
  authExpiredListeners.forEach((cb) => {
    try {
      cb();
    } catch {
      // Ignore individual subscriber failures
    }
  });
}

export const apiClient = createClient<paths>({
  baseUrl: API_BASE.replace(/\/api\/v1\/?$/, "")
});

let refreshPromise: Promise<string | null> | null = null;

export async function refreshAccessToken(): Promise<string | null> {
  const tokens = getStoredTokens();
  if (!tokens?.refreshToken) {
    return null;
  }

  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_BASE.replace(/\/$/, "")}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: tokens.refreshToken })
        });
        if (!res.ok) {
          setStoredTokens(null);
          notifyAuthExpired();
          return null;
        }
        const data = (await res.json()) as {
          access_token: string;
          refresh_token: string;
        };
        setStoredTokens({
          accessToken: data.access_token,
          refreshToken: data.refresh_token
        });
        return data.access_token;
      } catch {
        setStoredTokens(null);
        notifyAuthExpired();
        return null;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

apiClient.use({
  async onRequest({ request }) {
    const tokens = getStoredTokens();
    if (tokens?.accessToken) {
      request.headers.set("Authorization", `Bearer ${tokens.accessToken}`);
    }
    return request;
  },
  async onResponse({ request, response }) {
    if (
      response.status !== 401 ||
      request.url.includes("/auth/refresh") ||
      request.url.includes("/auth/login")
    ) {
      return response;
    }
    const newAccessToken = await refreshAccessToken();
    if (!newAccessToken) {
      setStoredTokens(null);
      notifyAuthExpired();
      return response;
    }
    const retried = new Request(request, {
      headers: new Headers(request.headers)
    });
    retried.headers.set("Authorization", `Bearer ${newAccessToken}`);
    const retriedResponse = await fetch(retried);
    if (retriedResponse.status === 401) {
      setStoredTokens(null);
      notifyAuthExpired();
    }
    return retriedResponse;
  }
});

export function extractApiError(
  error: unknown,
  fallback = "Request failed"
): string {
  if (!error) return fallback;
  if (typeof error === "string") return error.trim() || fallback;
  if (error instanceof Error) return error.message.trim() || fallback;
  if (typeof error === "object") {
    const record = error as { detail?: unknown; message?: unknown };
    if (typeof record.detail === "string") {
      return record.detail.trim() || fallback;
    }
    if (Array.isArray(record.detail)) {
      const parts = record.detail
        .map((item) => {
          if (typeof item === "string") return item.trim();
          if (item && typeof item === "object") {
            const { msg, loc } = item as { msg?: unknown; loc?: unknown[] };
            const msgText = typeof msg === "string" ? msg.trim() : "";
            if (!msgText) return "";
            if (Array.isArray(loc) && loc.length > 0) {
              const field = loc
                .filter((segment) => segment !== "body" && segment !== "query" && segment !== "path")
                .map(String)
                .join(".");
              return field ? `${field}: ${msgText}` : msgText;
            }
            return msgText;
          }
          return "";
        })
        .filter(Boolean);
      if (parts.length > 0) {
        return parts.join("; ");
      }
    }
    if (typeof record.message === "string") {
      return record.message.trim() || fallback;
    }
  }
  return fallback;
}

export async function downloadApiBlob(apiPath: string): Promise<Blob> {
  const baseOrigin = API_BASE.replace(/\/api\/v1\/?$/, "").replace(/\/$/, "");
  const url = apiPath.startsWith("http")
    ? apiPath
    : apiPath.startsWith("/api/")
      ? `${baseOrigin}${apiPath}`
      : `${API_BASE.replace(/\/$/, "")}${apiPath.startsWith("/") ? apiPath : `/${apiPath}`}`;

  const doFetch = (token?: string) => {
    const headers = new Headers();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    return fetch(url, { method: "GET", headers });
  };

  let response = await doFetch(getStoredTokens()?.accessToken);
  if (response.status === 401) {
    const newAccessToken = await refreshAccessToken();
    if (!newAccessToken) {
      setStoredTokens(null);
      notifyAuthExpired();
      throw new Error("Session expired. Please sign in again.");
    }
    response = await doFetch(newAccessToken);
    if (response.status === 401) {
      setStoredTokens(null);
      notifyAuthExpired();
      throw new Error("Session expired. Please sign in again.");
    }
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      try {
        const text = await response.text();
        if (text) payload = text;
      } catch {
        // Ignore body parse errors
      }
    }
    throw new Error(
      extractApiError(payload, `Request failed (${response.status})`)
    );
  }

  return response.blob();
}

export function getApiBaseUrl(): string {
  return API_BASE;
}

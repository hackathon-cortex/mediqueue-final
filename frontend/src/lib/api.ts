import createClient from "openapi-fetch";

import type { paths } from "./api.schema";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

const TOKEN_STORAGE_KEY = "roshan_hms_tokens";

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

export const apiClient = createClient<paths>({
  baseUrl: API_BASE.replace(/\/api\/v1\/?$/, "")
});

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const tokens = getStoredTokens();
  if (!tokens?.refreshToken) return null;

  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: tokens.refreshToken })
        });
        if (!res.ok) {
          setStoredTokens(null);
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
    if (response.status !== 401 || request.url.includes("/auth/refresh")) {
      return response;
    }
    const newAccessToken = await refreshAccessToken();
    if (!newAccessToken) {
      return response;
    }
    const retried = new Request(request, {
      headers: new Headers(request.headers)
    });
    retried.headers.set("Authorization", `Bearer ${newAccessToken}`);
    return fetch(retried);
  }
});

export function getApiBaseUrl(): string {
  return API_BASE;
}

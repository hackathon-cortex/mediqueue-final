"use client";

import { Bell } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

type NotificationMessageRead = components["schemas"]["NotificationMessageRead"];

export function NotificationBell() {
  const t = useTranslations("notifications");
  const tCommon = useTranslations("common");
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationMessageRead[]>([]);
  const [loading, setLoading] = useState(false);

  const loadNotifications = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    const { data } = await apiClient.GET("/api/v1/notifications");
    if (data) {
      setItems(data);
    }
    setLoading(false);
  }, [user]);

  useEffect(() => {
    void loadNotifications();
    const id = setInterval(() => void loadNotifications(), 20000);
    return () => clearInterval(id);
  }, [loadNotifications]);

  const markRead = async (id: string) => {
    const { data } = await apiClient.PATCH("/api/v1/notifications/{notification_id}/read", {
      params: { path: { notification_id: id } }
    });
    if (data) {
      setItems((prev) => prev.map((it) => (it.id === id ? data : it)));
    }
  };

  const markAllRead = async () => {
    const unread = items.filter((it) => !it.is_read);
    await Promise.all(unread.map((it) => markRead(it.id)));
  };

  const unreadCount = items.filter((item) => !item.is_read).length;

  return (
    <div className="relative">
      <button
        type="button"
        aria-label={t("title")}
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) void loadNotifications();
        }}
        className="relative inline-flex min-h-[40px] min-w-[40px] items-center justify-center rounded-lg border border-border bg-card text-foreground hover:bg-muted"
      >
        <Bell className="h-4 w-4" />
        {unreadCount > 0 && (
          <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-white">
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-40 mt-2 w-80 rounded-xl border border-border bg-card p-3 shadow-xl">
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="text-sm font-semibold">{t("title")}</span>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={() => void markAllRead()}
                className="text-xs font-medium text-primary hover:underline"
              >
                {t("markAllRead")}
              </button>
            )}
          </div>
          <div className="mt-2 max-h-72 space-y-2 overflow-y-auto">
            {loading && items.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">
                {tCommon("loading")}
              </p>
            ) : items.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">
                {t("empty")}
              </p>
            ) : (
              items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    if (!item.is_read) void markRead(item.id);
                  }}
                  className={`w-full rounded-lg p-2.5 text-left text-xs transition ${
                    item.is_read
                      ? "bg-background text-muted-foreground"
                      : "bg-primary/5 font-medium text-foreground"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{item.title}</span>
                    <span className="text-[10px] uppercase text-muted-foreground">
                      {item.channel}
                    </span>
                  </div>
                  <p className="mt-0.5 line-clamp-2">{item.body}</p>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

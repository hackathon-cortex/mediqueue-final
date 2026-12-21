"use client";

import { Bell } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Button } from "./Button";
import { useToast } from "./Toast";

type NotificationMessageRead = components["schemas"]["NotificationMessageRead"];

export function NotificationBell() {
  const t = useTranslations("notifications");
  const tCommon = useTranslations("common");
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationMessageRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const lastLoadFailedRef = useRef(false);

  const loadNotifications = useCallback(
    async (explicit = false) => {
      if (!user) return;
      setLoading(true);
      try {
        const { data, error } = await apiClient.GET("/api/v1/notifications");
        if (error) {
          if (explicit || !lastLoadFailedRef.current) {
            pushToast({
              title: tCommon("errorGeneric"),
              description: extractApiError(error, tCommon("errorGeneric")),
              variant: "error"
            });
          }
          lastLoadFailedRef.current = true;
        } else if (data) {
          lastLoadFailedRef.current = false;
          setItems(data);
        }
      } catch (err) {
        if (explicit || !lastLoadFailedRef.current) {
          pushToast({
            title: tCommon("errorGeneric"),
            description: extractApiError(err, tCommon("errorGeneric")),
            variant: "error"
          });
        }
        lastLoadFailedRef.current = true;
      } finally {
        setLoading(false);
      }
    },
    [user, pushToast, tCommon]
  );

  useEffect(() => {
    void loadNotifications(false);
    const id = setInterval(() => void loadNotifications(false), 20000);
    return () => clearInterval(id);
  }, [loadNotifications]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    const handleClickOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handleClickOutside);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [open]);

  const markRead = async (id: string) => {
    try {
      const { data, error } = await apiClient.PATCH(
        "/api/v1/notifications/{notification_id}/read",
        {
          params: { path: { notification_id: id } }
        }
      );
      if (error) {
        pushToast({
          title: tCommon("errorGeneric"),
          description: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      if (data) {
        setItems((prev) => prev.map((it) => (it.id === id ? data : it)));
      }
    } catch (err) {
      pushToast({
        title: tCommon("errorGeneric"),
        description: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    }
  };

  const markAllRead = async () => {
    if (markingAll) return;
    const unread = items.filter((it) => !it.is_read);
    if (unread.length === 0) return;

    setMarkingAll(true);
    try {
      await Promise.all(unread.map((it) => markRead(it.id)));
    } finally {
      setMarkingAll(false);
    }
  };

  const unreadCount = items.filter((item) => !item.is_read).length;

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        aria-label={t("title")}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) void loadNotifications(true);
        }}
        className="relative inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg border border-border bg-card text-foreground shadow-subtle transition-colors duration-150 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        <Bell className="h-4 w-4" aria-hidden="true" />
        {unreadCount > 0 && (
          <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={t("title")}
          className="absolute right-0 z-40 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-card p-3 shadow-large sm:w-80"
        >
          <div className="flex items-center justify-between gap-2 border-b border-border pb-2">
            <span className="text-sm font-semibold text-foreground">
              {t("title")}
            </span>
            {unreadCount > 0 && (
              <Button
                variant="ghost"
                size="sm"
                loading={markingAll}
                onClick={() => void markAllRead()}
                className="px-2 text-xs text-primary hover:text-primary"
              >
                {t("markAllRead")}
              </Button>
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
                  className={cn(
                    "min-h-[44px] w-full rounded-lg p-2.5 text-left text-xs transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                    item.is_read
                      ? "bg-surface-subtle text-muted-foreground hover:bg-muted/70"
                      : "bg-primary/5 font-medium text-foreground hover:bg-primary/10"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      {item.title}
                    </span>
                    <span className="shrink-0 text-[10px] uppercase text-muted-foreground">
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

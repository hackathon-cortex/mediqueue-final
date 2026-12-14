"use client";

import { Bell } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

export interface NotificationItem {
  id: string;
  title: string;
  read: boolean;
}

export function NotificationBell() {
  const t = useTranslations("notifications");
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([
    { id: "initial", title: t("sampleQueue"), read: false }
  ]);

  const unreadCount = items.filter((item) => !item.read).length;

  return (
    <div className="relative">
      <button
        type="button"
        aria-label={t("title")}
        onClick={() => setOpen((v) => !v)}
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
                onClick={() =>
                  setItems((prev) => prev.map((it) => ({ ...it, read: true })))
                }
                className="text-xs font-medium text-primary hover:underline"
              >
                {t("markAllRead")}
              </button>
            )}
          </div>
          <div className="mt-2 max-h-60 space-y-2 overflow-y-auto">
            {items.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">
                {t("empty")}
              </p>
            ) : (
              items.map((item) => (
                <div
                  key={item.id}
                  className={`rounded-lg p-2.5 text-xs ${
                    item.read ? "bg-background text-muted-foreground" : "bg-primary/5 text-foreground"
                  }`}
                >
                  {item.title}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

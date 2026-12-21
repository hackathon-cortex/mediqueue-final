"use client";

import { AlertTriangle, WifiOff } from "lucide-react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";
import type { WsStatus } from "@/lib/ws";

interface WsStatusBannerProps {
  status: WsStatus;
  className?: string;
}

export function WsStatusBanner({ status, className }: WsStatusBannerProps) {
  const t = useTranslations("common");

  if (status === "open") {
    return null;
  }

  const isConnecting = status === "connecting";

  return (
    <div
      role="alert"
      aria-live="polite"
      className={cn(
        "flex items-center gap-2.5 rounded-lg border px-4 py-2.5 text-xs font-medium shadow-subtle",
        isConnecting
          ? "border-status-warning-border bg-status-warning-bg text-status-warning-fg"
          : "border-status-danger-border bg-status-danger-bg text-status-danger-fg",
        className
      )}
    >
      {isConnecting ? (
        <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
      ) : (
        <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
      )}
      <span>
        {isConnecting ? t("wsReconnecting") : t("wsDisconnectedBanner")}
      </span>
    </div>
  );
}

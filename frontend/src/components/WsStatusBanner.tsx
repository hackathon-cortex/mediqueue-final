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
        "flex items-center gap-2.5 rounded-xl border px-4 py-2.5 text-xs font-medium shadow-sm",
        isConnecting
          ? "border-amber-300 bg-amber-50 text-amber-900"
          : "border-red-300 bg-red-50 text-red-900",
        className
      )}
    >
      {isConnecting ? (
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
      ) : (
        <WifiOff className="h-4 w-4 shrink-0 text-red-600" />
      )}
      <span>
        {isConnecting ? t("wsReconnecting") : t("wsDisconnectedBanner")}
      </span>
    </div>
  );
}

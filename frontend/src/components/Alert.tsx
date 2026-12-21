"use client";

import { AlertCircle, CheckCircle2, Info, X, XCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { cn } from "@/lib/utils";

type AlertType = "error" | "success" | "info" | "warning";

interface AlertProps {
  type?: AlertType;
  title?: string;
  message: string;
  dismissible?: boolean;
  className?: string;
}

const ALERT_CONFIG = {
  error: {
    bg: "border-red-200 bg-red-50",
    text: "text-red-800",
    icon: XCircle,
    iconColor: "text-red-500"
  },
  success: {
    bg: "border-emerald-200 bg-emerald-50",
    text: "text-emerald-800",
    icon: CheckCircle2,
    iconColor: "text-emerald-500"
  },
  info: {
    bg: "border-teal-200 bg-teal-50",
    text: "text-teal-900",
    icon: Info,
    iconColor: "text-teal-600"
  },
  warning: {
    bg: "border-amber-200 bg-amber-50",
    text: "text-amber-800",
    icon: AlertCircle,
    iconColor: "text-amber-500"
  }
} as const;

export function Alert({
  type = "info",
  title,
  message,
  dismissible = false,
  className
}: AlertProps) {
  const tCommon = useTranslations("common");
  const [dismissed, setDismissed] = useState(false);
  if (dismissed) return null;

  const config = ALERT_CONFIG[type];
  const Icon = config.icon;

  return (
    <div
      role={type === "error" || type === "warning" ? "alert" : "status"}
      className={cn(
        "flex items-start gap-3 rounded-xl border px-4 py-3 text-sm",
        config.bg,
        config.text,
        className
      )}
    >
      <Icon
        className={cn("mt-0.5 h-5 w-5 shrink-0", config.iconColor)}
        aria-hidden="true"
      />
      <div className="min-w-0 flex-1">
        {title && <div className="mb-0.5 font-semibold">{title}</div>}
        <div className={title ? "opacity-90" : ""}>{message}</div>
      </div>
      {dismissible && (
        <button
          type="button"
          aria-label={tCommon("close")}
          onClick={() => setDismissed(true)}
          className="-mr-2 -mt-2 inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-lg opacity-70 transition-opacity hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

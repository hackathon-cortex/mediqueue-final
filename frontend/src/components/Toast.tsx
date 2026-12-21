"use client";

import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  createContext,
  useCallback,
  useContext,
  useState,
  type ReactNode
} from "react";

import { cn } from "@/lib/utils";

export type ToastVariant = "success" | "error" | "info";

interface ToastItem {
  id: string;
  title: string;
  description?: string;
  variant: ToastVariant;
}

interface ToastContextValue {
  pushToast: (toast: Omit<ToastItem, "id">) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const tCommon = useTranslations("common");
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback(
    (toast: Omit<ToastItem, "id">) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev, { ...toast, id }]);
      setTimeout(() => dismiss(id), 4500);
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div
        aria-live="polite"
        className="fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2 px-4 sm:px-0"
      >
        {toasts.map((item) => (
          <div
            key={item.id}
            className={cn(
              "flex items-start gap-3 rounded-lg border bg-card p-3.5 shadow-medium",
              item.variant === "error" &&
                "border-status-danger-border bg-status-danger-bg text-status-danger-fg",
              item.variant === "success" &&
                "border-status-success-border bg-status-success-bg text-status-success-fg",
              item.variant === "info" &&
                "border-status-info-border bg-status-info-bg text-status-info-fg"
            )}
          >
            {item.variant === "success" ? (
              <CheckCircle2
                className="mt-0.5 h-5 w-5 shrink-0 text-status-success-fg"
                aria-hidden="true"
              />
            ) : item.variant === "error" ? (
              <AlertTriangle
                className="mt-0.5 h-5 w-5 shrink-0 text-status-danger-fg"
                aria-hidden="true"
              />
            ) : (
              <Info
                className="mt-0.5 h-5 w-5 shrink-0 text-status-info-fg"
                aria-hidden="true"
              />
            )}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-foreground">
                {item.title}
              </p>
              {item.description && (
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {item.description}
                </p>
              )}
            </div>
            <button
              type="button"
              aria-label={tCommon("close")}
              onClick={() => dismiss(item.id)}
              className="inline-flex min-h-[44px] min-w-[44px] -mr-1.5 -mt-1.5 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors duration-150 hover:bg-muted/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within ToastProvider");
  }
  return ctx;
}

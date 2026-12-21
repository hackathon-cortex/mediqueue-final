import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

interface StatCardProps {
  icon: LucideIcon;
  label: string;
  value: string | number;
  sub?: string;
  iconColor?: string;
  iconBg?: string;
  trend?: { value: number; label: string };
  className?: string;
}

export function StatCard({
  icon: Icon,
  label,
  value,
  sub,
  iconColor = "text-teal-600",
  iconBg = "bg-teal-50",
  trend,
  className
}: StatCardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-border-muted bg-card p-5 shadow-subtle",
        className
      )}
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <div
          className={cn(
            "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
            iconBg
          )}
        >
          <Icon className={cn("h-5 w-5", iconColor)} aria-hidden="true" />
        </div>
        {trend && (
          <div
            className={cn(
              "rounded-full px-2 py-0.5 text-xs font-semibold",
              trend.value >= 0
                ? "bg-emerald-50 text-emerald-700"
                : "bg-red-50 text-red-700"
            )}
          >
            {trend.value >= 0 ? "↑" : "↓"} {Math.abs(trend.value)}% {trend.label}
          </div>
        )}
      </div>
      <div className="mb-0.5 font-display text-2xl font-bold text-text-primary">
        {value}
      </div>
      <div className="text-sm text-text-tertiary">{label}</div>
      {sub && <div className="mt-1 text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
}

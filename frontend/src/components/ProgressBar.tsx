import { cn } from "@/lib/utils";

interface ProgressBarProps {
  value: number;
  max?: number;
  label?: string;
  showValue?: boolean;
  color?: "teal" | "red" | "amber" | "emerald" | "blue";
  size?: "sm" | "md" | "lg";
  className?: string;
}

const COLOR_STYLES = {
  teal: "bg-teal-500",
  red: "bg-red-500",
  amber: "bg-amber-500",
  emerald: "bg-emerald-500",
  blue: "bg-blue-500"
} as const;

const SIZE_STYLES = {
  sm: "h-1.5",
  md: "h-2.5",
  lg: "h-4"
} as const;

export function ProgressBar({
  value,
  max = 100,
  label,
  showValue = false,
  color = "teal",
  size = "md",
  className
}: ProgressBarProps) {
  const safeMax = max > 0 ? max : 100;
  const pct = Math.min(100, Math.max(0, (value / safeMax) * 100));

  return (
    <div className={cn("w-full", className)}>
      {(label || showValue) && (
        <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-text-tertiary">
          {label && <span>{label}</span>}
          {showValue && (
            <span className="font-mono">
              {value}/{safeMax}
            </span>
          )}
        </div>
      )}
      <div
        role="progressbar"
        aria-valuenow={Math.round(pct)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label ?? "Progress"}
        className={cn(
          "w-full overflow-hidden rounded-full bg-border-muted",
          SIZE_STYLES[size]
        )}
      >
        <div
          className={cn(
            "h-full rounded-full transition-all duration-700 ease-out",
            COLOR_STYLES[color]
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

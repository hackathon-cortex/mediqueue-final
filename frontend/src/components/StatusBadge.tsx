import { Badge, type BadgeTone } from "./Badge";

export type StatusTone = BadgeTone;

export function StatusBadge({
  label,
  tone = "neutral",
  className
}: {
  label: string;
  tone?: StatusTone;
  className?: string;
}) {
  return (
    <Badge tone={tone} className={className}>
      {label}
    </Badge>
  );
}

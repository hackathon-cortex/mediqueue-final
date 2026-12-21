import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

interface CardProps {
  children: ReactNode;
  className?: string;
  hover?: boolean;
  glass?: boolean;
}

export function Card({
  children,
  className,
  hover = false,
  glass = false
}: CardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border p-6",
        glass
          ? "glass-card"
          : "border-border-muted bg-card shadow-subtle",
        hover && "transition-shadow duration-200 hover:shadow-medium",
        className
      )}
    >
      {children}
    </div>
  );
}

export function CardHeader({
  children,
  className
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={cn("mb-5", className)}>{children}</div>;
}

export function CardTitle({
  children,
  className
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <h3
      className={cn(
        "font-display text-lg font-bold text-text-primary",
        className
      )}
    >
      {children}
    </h3>
  );
}

export function CardDescription({
  children,
  className
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <p className={cn("mt-1 text-sm text-text-tertiary", className)}>
      {children}
    </p>
  );
}

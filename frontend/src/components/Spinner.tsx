import { cn } from "@/lib/utils";

interface SpinnerProps {
  size?: "sm" | "md" | "lg";
  className?: string;
}

const SIZES = {
  sm: "h-4 w-4 border-2",
  md: "h-8 w-8 border-[3px]",
  lg: "h-12 w-12 border-4"
} as const;

export function Spinner({ size = "md", className }: SpinnerProps) {
  return (
    <div
      role="status"
      aria-label="Loading"
      className={cn(
        "animate-spin rounded-full border-teal-500 border-t-transparent",
        SIZES[size],
        className
      )}
    />
  );
}

export function PageLoader({ message = "Loading..." }: { message?: string }) {
  return (
    <div className="flex min-h-[300px] flex-col items-center justify-center gap-4">
      <Spinner size="lg" />
      <p className="animate-pulse text-sm text-text-tertiary">{message}</p>
    </div>
  );
}

export function FullPageLoader({ message = "Loading..." }: { message?: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-mesh">
      <div className="flex flex-col items-center gap-4">
        <div className="relative">
          <Spinner size="lg" />
          <div className="pointer-events-none absolute inset-0 rounded-full border-4 border-teal-100" />
        </div>
        <p className="text-sm text-text-tertiary">{message}</p>
      </div>
    </div>
  );
}

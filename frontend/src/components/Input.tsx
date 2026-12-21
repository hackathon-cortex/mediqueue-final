import {
  forwardRef,
  type InputHTMLAttributes,
  type TextareaHTMLAttributes
} from "react";

import { cn } from "@/lib/utils";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  error?: boolean;
}

export interface TextareaProps
  extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  error?: boolean;
}

const BASE_CONTROL_CLASSES =
  "w-full rounded-xl border border-input bg-white/80 px-4 py-2.5 text-sm text-foreground backdrop-blur-sm placeholder:text-tertiary transition-all duration-200 focus-visible:border-transparent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-400 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50";

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ error = false, className, type = "text", ...props }, ref) => {
    return (
      <input
        ref={ref}
        type={type}
        aria-invalid={error || props["aria-invalid"] || undefined}
        className={cn(
          "min-h-[44px]",
          BASE_CONTROL_CLASSES,
          error && "border-destructive focus-visible:ring-destructive",
          className
        )}
        {...props}
      />
    );
  }
);

Input.displayName = "Input";

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ error = false, className, ...props }, ref) => {
    return (
      <textarea
        ref={ref}
        aria-invalid={error || props["aria-invalid"] || undefined}
        className={cn(
          "min-h-[88px]",
          BASE_CONTROL_CLASSES,
          error && "border-destructive focus-visible:ring-destructive",
          className
        )}
        {...props}
      />
    );
  }
);

Textarea.displayName = "Textarea";

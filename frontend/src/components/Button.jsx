import React from "react";
import { cn } from "@/utils.js";
import { Loader as Loader2 } from "lucide-react";

const variants = {
  default:
    "bg-primary text-primary-foreground hover:bg-primary-hover shadow-glow-subtle",
  secondary:
    "bg-transparent border border-border text-primary-text hover:bg-surface-hover hover:border-primary/40",
  outline:
    "bg-transparent border border-border text-primary-text hover:bg-surface-hover hover:border-primary/40",
  ghost:
    "bg-transparent text-secondary-text border border-transparent hover:bg-surface-hover hover:text-primary-text",
};

const sizes = {
  default: "h-11 px-4 text-sm",
  sm: "h-9 px-3 text-sm",
  lg: "h-11 px-6 text-sm",
};

export function Button({
  className,
  variant = "default",
  size = "default",
  isLoading = false,
  disabled,
  title,
  children,
  ...props
}) {
  return (
    <button
      className={cn(
        "rounded-lg font-medium transition-all duration-ui ease-ui",
        "disabled:opacity-50 disabled:cursor-not-allowed disabled:pointer-events-auto",
        "flex items-center justify-center gap-2",
        "focus-visible:outline-none focus-visible:shadow-focus-glow",
        variants[variant],
        sizes[size],
        className
      )}
      disabled={disabled || isLoading}
      title={title}
      aria-label={isLoading ? "Loading..." : title}
      {...props}
    >
      {isLoading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

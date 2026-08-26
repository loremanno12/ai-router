import React from "react";
import { cn } from "@/utils.js";

export function Card({ className, children, ...props }) {
  return (
    <div
      className={cn(
        "rounded-lg border border-border bg-surface p-5",
        "transition-all duration-ui ease-ui",
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export function CardHeader({ className, children, ...props }) {
  return (
    <div className={cn("space-y-1.5", className)} {...props}>
      {children}
    </div>
  );
}

export function CardTitle({ className, children, ...props }) {
  return (
    <h3
      className={cn("text-sm font-medium text-primary-text", className)}
      {...props}
    >
      {children}
    </h3>
  );
}

export function CardDescription({ className, children, ...props }) {
  return (
    <p className={cn("text-sm text-secondary-text", className)} {...props}>
      {children}
    </p>
  );
}

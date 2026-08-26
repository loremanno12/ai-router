import React from "react";
import { cn } from "@/utils.js";

export function Textarea({ className, disabled, ...props }) {
  return (
    <textarea
      spellCheck={false}
      className={cn(
        "w-full min-h-prompt p-4 rounded-lg",
        "bg-surface border border-border text-primary-text text-sm leading-relaxed",
        "placeholder:text-muted-text placeholder:not-italic placeholder:font-normal",
        "resize-none overflow-y-auto",
        "transition-all duration-ui ease-ui",
        "focus:outline-none focus:border-primary focus:shadow-focus-glow",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        className
      )}
      disabled={disabled}
      {...props}
    />
  );
}

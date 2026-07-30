import { forwardRef } from "react";
import { cn } from "@/utils.js";

const Input = forwardRef(({ className, type, ...props }, ref) => (
  <input
    type={type}
    className={cn(
      "flex h-10 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm",
      "text-primary-text placeholder:text-muted-text placeholder:not-italic",
      "transition-all duration-ui ease-ui",
      "focus-visible:outline-none focus-visible:border-primary focus-visible:shadow-focus-glow",
      "disabled:cursor-not-allowed disabled:opacity-50",
      "file:border-0 file:bg-transparent file:text-sm file:font-medium",
      className
    )}
    ref={ref}
    {...props}
  />
));
Input.displayName = "Input";

export { Input };

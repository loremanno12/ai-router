import { forwardRef } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/utils.js";

const Select = forwardRef(({ className, children, ...props }, ref) => (
  <div className="relative" ref={ref}>
    <select
      className={cn(
        "flex h-10 w-full items-center justify-between rounded-full border border-border bg-surface",
        "px-4 py-2 pr-10 text-sm text-primary-text appearance-none cursor-pointer",
        "transition-all duration-ui ease-ui",
        "focus:outline-none focus:border-primary focus:shadow-focus-glow",
        "disabled:cursor-not-allowed disabled:opacity-50",
        "[&>option]:rounded-lg [&>option]:bg-surface [&>option]:text-primary-text",
        className
      )}
      {...props}
    >
      {children}
    </select>
    <ChevronDown className="absolute right-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-secondary-text pointer-events-none" aria-hidden="true" />
  </div>
));
Select.displayName = "Select";

const SelectItem = forwardRef(({ className, children, ...props }, ref) => (
  <option
    ref={ref}
    className={cn("bg-surface text-primary-text", className)}
    {...props}
  >
    {children}
  </option>
));
SelectItem.displayName = "SelectItem";

export { Select, SelectItem };

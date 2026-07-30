import { forwardRef } from "react";
import { cn } from "@/utils.js";

const RadioGroup = forwardRef(({ className, children, ...props }, ref) => (
  <div 
    ref={ref} 
    className={cn("flex flex-wrap gap-4", className)} 
    role="radiogroup"
    {...props}
  >
    {children}
  </div>
));
RadioGroup.displayName = "RadioGroup";

const RadioGroupItem = forwardRef(
  ({ className, id, value, checked, onChange, children, ...props }, ref) => (
    <div className="flex items-center gap-2">
      <input
        type="radio"
        id={id}
        value={value}
        checked={checked}
        onChange={onChange}
        ref={ref}
        className={cn(
          "h-4 w-4 rounded-full border border-border accent-primary cursor-pointer",
          "focus:outline-none focus-visible:shadow-focus-glow",
          "disabled:cursor-not-allowed disabled:opacity-50",
          className
        )}
        {...props}
      />
      <label
        htmlFor={id}
        className="text-sm font-medium text-primary-text cursor-pointer select-none"
      >
        {children}
      </label>
    </div>
  )
);
RadioGroupItem.displayName = "RadioGroupItem";

export { RadioGroup, RadioGroupItem };

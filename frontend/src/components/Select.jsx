import { useState, forwardRef } from "react";
import { ChevronDown, Check } from "lucide-react";
import { cn } from "@/utils.js";

const Select = forwardRef(({ className, children, value, onChange, placeholder, ...props }, ref) => {
  const [isOpen, setIsOpen] = useState(false);
  
  // Find the selected item text
  const selectedChild = Array.isArray(children) 
    ? children.find(child => child.props.value === value)
    : children.find?.(child => child.props.value === value);
  const selectedText = selectedChild?.props.children || placeholder;

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className={cn(
          "flex h-10 w-full items-center justify-between rounded-full border border-border bg-surface",
          "px-4 py-2 pr-10 text-sm text-primary-text cursor-pointer",
          "transition-all duration-ui ease-ui",
          "focus:outline-none focus:border-primary focus:shadow-focus-glow",
          "disabled:cursor-not-allowed disabled:opacity-50",
          isOpen ? "border-primary shadow-focus-glow" : "",
          className
        )}
        {...props}
      >
        <span className={cn(selectedText === placeholder ? "text-muted-text" : "text-primary-text")}>
          {selectedText}
        </span>
        <ChevronDown className={cn("h-4 w-4 text-secondary-text transition-transform duration-ui", isOpen ? "rotate-180" : "")} />
      </button>
      
      {isOpen && (
        <>
          <div 
            className="fixed inset-0 z-40" 
            onClick={() => setIsOpen(false)}
          />
          <div className={cn(
            "absolute z-50 mt-2 w-full rounded-xl border border-border bg-surface p-1 shadow-glow-subtle",
            "animate-fade-in"
          )}>
            {Array.isArray(children) 
              ? children.map(child => React.cloneElement(child, { 
                  key: child.props.value, 
                  isSelected: child.props.value === value,
                  onClick: () => {
                    onChange({ target: { value: child.props.value } });
                    setIsOpen(false);
                  }
                }))
              : React.cloneElement(children, {
                  isSelected: children.props.value === value,
                  onClick: () => {
                    onChange({ target: { value: children.props.value } });
                    setIsOpen(false);
                  }
                })
            }
          </div>
        </>
      )}
    </div>
  );
});
Select.displayName = "Select";

const SelectItem = forwardRef(({ className, children, isSelected, onClick, ...props }, ref) => (
  <button
    ref={ref}
    type="button"
    onClick={onClick}
    className={cn(
      "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm",
      "transition-all duration-ui ease-ui",
      isSelected 
        ? "bg-primary/10 text-primary font-medium" 
        : "text-primary-text hover:bg-surface-hover",
      className
    )}
    {...props}
  >
    {isSelected && <Check className="h-4 w-4 shrink-0" />}
    <span className={cn(isSelected ? "" : "ml-6")}>{children}</span>
  </button>
));
SelectItem.displayName = "SelectItem";

export { Select, SelectItem };

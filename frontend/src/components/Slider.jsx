import { forwardRef } from "react";
import { cn } from "@/utils.js";

const Slider = forwardRef(
  (
    { className, min = 0, max = 100, step = 1, value, onChange, ...props },
    ref
  ) => (
    <div className="relative w-full flex items-center">
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={onChange}
        ref={ref}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={value}
        aria-valuetext={`${value}`}
        className={cn(
          "w-full h-1.5 appearance-none cursor-pointer rounded-pill bg-border",
          "accent-primary",
          "[&::-webkit-slider-runnable-track]:h-1.5 [&::-webkit-slider-runnable-track]:rounded-pill [&::-webkit-slider-runnable-track]:bg-border",
          "[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:h-4",
          "[&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-primary",
          "[&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:shadow-glow-subtle",
          "[&::-webkit-slider-thumb]:transition-all [&::-webkit-slider-thumb]:duration-ui",
          "[&::-webkit-slider-thumb]:hover:bg-primary-hover",
          "[&::-webkit-slider-thumb]:mt-[-5px]",
          "[&::-moz-range-track]:h-1.5 [&::-moz-range-track]:rounded-pill [&::-moz-range-track]:bg-border",
          "[&::-moz-range-thumb]:w-4 [&::-moz-range-thumb]:h-4 [&::-moz-range-thumb]:rounded-full",
          "[&::-moz-range-thumb]:bg-primary [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:cursor-pointer",
          "focus-visible:outline-none",
          className
        )}
        {...props}
      />
    </div>
  )
);
Slider.displayName = "Slider";

export { Slider };

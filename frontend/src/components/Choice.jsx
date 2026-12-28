/** Two or three alternatives side by side. Native radio buttons: the arrow keys come for free. */
export function Choice({ name, label, options, value, onChange, className = "" }) {
  const selected = options.findIndex((option) => option.value === value);
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={`relative grid auto-cols-fr grid-flow-col rounded-control border border-line bg-app/70 p-[3px] ${className}`}
    >
      <span
        aria-hidden="true"
        className="thumb absolute inset-y-[3px] left-[3px] rounded-inner transition-transform duration-300 ease-out"
        style={{
          width: `calc((100% - 6px) / ${options.length})`,
          transform: `translateX(${selected * 100}%)`,
        }}
      />
      {options.map(({ value: option, label: text, hint, icon: Icon }) => (
        <label key={option} title={hint} className="relative cursor-pointer select-none">
          <input
            type="radio"
            name={name}
            value={option}
            checked={option === value}
            onChange={() => onChange(option)}
            className="peer sr-only"
          />
          <span className="flex h-[38px] items-center justify-center gap-1 rounded-inner sm:h-9 px-1 text-[12px] font-medium text-body transition-colors hover:text-strong peer-checked:text-strong peer-focus-visible:ring-2 peer-focus-visible:ring-primary/70 min-[400px]:gap-1.5 min-[400px]:px-2.5 min-[400px]:text-[13px] sm:px-3.5 peer-checked:[&>svg]:text-lavender">
            {Icon && (
              <Icon className="hidden h-[15px] w-[15px] shrink-0 transition-colors min-[360px]:block" strokeWidth={1.75} />
            )}
            {text}
          </span>
        </label>
      ))}
    </div>
  );
}

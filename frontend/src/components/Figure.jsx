/** One number of the answer, with its name and a line that explains it. */
export function Figure({ label, value, detail, icon: Icon, children }) {
  return (
    <div className="tile flex flex-col rounded-control px-3.5 py-3 xl:px-4 xl:py-3.5">
      <dt className="flex items-center justify-between text-[12px] text-muted">
        {label}
        <Icon className="hidden h-4 w-4 text-lavender/80 xl:block" strokeWidth={1.75} />
      </dt>
      <dd className="flex flex-1 flex-col">
        <span className="block text-[18px] font-semibold tabular-nums leading-snug tracking-tight text-strong xl:mt-1 xl:text-[clamp(1.25rem,1.55vw,1.625rem)]">
          {value}
        </span>
        <span className="mt-0.5 block text-balance text-[12px] leading-snug text-muted">{detail}</span>
        {children}
      </dd>
    </div>
  );
}

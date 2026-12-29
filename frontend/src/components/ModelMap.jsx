import { useEffect, useMemo, useRef, useState } from "react";
import { useTexts } from "../texts.jsx";
import { Source } from "./Source.jsx";

import { draw, MARGIN, NAME_SIZE, placeName } from "../map/layout.js";

const REACH = 28; // how close the pointer must be to a dot, in pixels

/**
 * Every model by cost and ability: the higher and the further left, the better.
 * With an answer it shows the chosen model and the ability that is needed.
 */
export function ModelMap({ models, needed = null, ranking = [], source = null, className = "" }) {
  const { t, formats } = useTexts();
  const [box, size] = useSize();
  const [near, setNear] = useState(null);

  const map = useMemo(() => (size ? draw(models, size) : null), [models, size]);
  const chosen = ranking[0] && map?.dots.find((dot) => dot.id === ranking[0].id);
  const others = new Set(ranking.slice(1).map((candidate) => candidate.id));
  const names = map && (chosen ? [placeName(chosen, chosen.model, size.width, NAME_SIZE.perBoldLetter)] : map.names);

  const findNearest = (event) => {
    const area = event.currentTarget.getBoundingClientRect();
    const [x, y] = [event.clientX - area.left, event.clientY - area.top];
    let best = null;
    let distance = REACH;
    for (const dot of map.dots) {
      const away = Math.hypot(dot.x - x, dot.y - y);
      if (away < distance) [best, distance] = [dot, away];
    }
    setNear(best);
  };

  return (
    <section className={`card appear min-h-0 flex-col p-5 ${className}`}>
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-[13px] text-muted">{t("map.title")}</h2>
        <p className="text-right text-[12px] text-muted">{t(chosen ? "map.hintAnswer" : "map.hintTypical")}</p>
      </div>
      <div ref={box} className="relative mt-3 min-h-0 flex-1">
        {map && (
          <svg
            width={size.width}
            height={size.height}
            role="img"
            aria-label={t("map.description", { count: models.length })}
            onPointerMove={findNearest}
            onPointerLeave={() => setNear(null)}
            className="absolute inset-0 text-[11px] tabular-nums"
          >
            <defs>
              <linearGradient id="frontier" x1="0" x2="1">
                <stop offset="0" stopColor="rgb(var(--lavender))" stopOpacity="0.15" />
                <stop offset="1" stopColor="rgb(var(--primary))" stopOpacity="0.9" />
              </linearGradient>
              <radialGradient id="halo">
                <stop offset="0" stopColor="rgb(var(--primary))" stopOpacity="0.65" />
                <stop offset="1" stopColor="rgb(var(--primary))" stopOpacity="0" />
              </radialGradient>
            </defs>

            {map.rows.map(({ value, y }) => (
              <g key={value}>
                <line x1={MARGIN.left} x2={size.width - MARGIN.right} y1={y} y2={y} className="stroke-line" />
                <text x={MARGIN.left - 10} y={y + 4} textAnchor="end" className="fill-muted">{value}</text>
              </g>
            ))}
            {map.columns.map(({ cost, x }) => (
              <text key={cost} x={x} y={size.height - 6} textAnchor="middle" className="fill-muted">
                {cost === 0 ? t("free") : formats.cost(cost)}
              </text>
            ))}

            {needed !== null && (
              <g>
                <rect
                  x={MARGIN.left}
                  width={size.width - MARGIN.left - MARGIN.right}
                  y={MARGIN.top}
                  height={Math.max(0, map.toY(needed) - MARGIN.top)}
                  className="fill-primary/[0.07]"
                />
                <line
                  x1={MARGIN.left}
                  x2={size.width - MARGIN.right}
                  y1={map.toY(needed)}
                  y2={map.toY(needed)}
                  strokeDasharray="4 4"
                  className="stroke-lavender/60"
                />
                <text
                  x={size.width - MARGIN.right}
                  y={map.toY(needed) + 15}
                  textAnchor="end"
                  className="map-name fill-lavender"
                >
                  {t("map.needed", { needed })}
                </text>
              </g>
            )}

            <polyline points={map.frontier} fill="none" stroke="url(#frontier)" strokeWidth="1.5" />
            {map.dots.map((dot) => (
              <circle
                key={dot.id}
                cx={dot.x}
                cy={dot.y}
                r={others.has(dot.id) ? 5 : 3.5}
                className={`transition-[cx,cy] duration-500 ease-out ${
                  others.has(dot.id)
                    ? "fill-lavender"
                    : needed !== null && dot.ability < needed
                      ? "fill-muted/40"
                      : "fill-lavender/50"
                }`}
              />
            ))}
            {chosen && (
              <g className="transition-transform duration-500 ease-out" style={{ transform: `translate(${chosen.x}px, ${chosen.y}px)` }}>
                <circle r="26" fill="url(#halo)" />
                <circle r="7" className="fill-strong" />
                <circle r="4" className="fill-primary" />
              </g>
            )}
            {names.map(({ id, name, x, y, isLeft }) => (
              <text
                key={id}
                x={x}
                y={y}
                textAnchor={isLeft ? "end" : "start"}
                className={`map-name ${chosen ? "fill-strong text-[13px] font-semibold" : "fill-body text-[12px]"}`}
              >
                {name}
              </text>
            ))}
            {near && <circle cx={near.x} cy={near.y} r="8" fill="none" className="stroke-strong" strokeWidth="1.5" />}
          </svg>
        )}
        {near && <Details dot={near} width={size.width} />}
        {models.length === 0 && (
          <p className="absolute inset-0 grid place-items-center text-balance px-16 text-center text-[14px]">{t("map.empty")}</p>
        )}
      </div>
      {source && (
        <div className="mt-3 border-t border-line pt-3">
          <Source source={source} note={t("map.typical")} />
        </div>
      )}
    </section>
  );
}

function Details({ dot, width }) {
  const { t, formats } = useTexts();
  const isRight = dot.x < width / 2;
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute z-10 w-max max-w-[15rem] rounded-control border border-line-strong bg-raised/95 px-3 py-2 text-[12px] leading-snug shadow-xl shadow-black/40 backdrop-blur"
      style={{
        top: dot.y,
        left: dot.x,
        transform: `translate(${isRight ? "14px" : "calc(-100% - 14px)"}, -50%)`,
      }}
    >
      <p className="font-medium text-strong">{dot.model}</p>
      <p className="text-muted">{dot.creator}</p>
      <p className="mt-1 tabular-nums">
        {t("ability")} {dot.ability} · {formats.cost(dot.cost_usd)} · {formats.time(dot.seconds)}
      </p>
    </div>
  );
}

/** Width and height of an element, kept up to date. */
function useSize() {
  const ref = useRef(null);
  const [size, setSize] = useState(null);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize(width > 0 && height > 0 ? { width: Math.round(width), height: Math.round(height) } : null);
    });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, size];
}

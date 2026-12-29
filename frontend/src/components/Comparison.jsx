import { useTexts } from "../texts.jsx";
import { Source } from "./Source.jsx";

const ALWAYS_SHOWN = 3; // the other alternatives only where the window is tall enough
// On a short desktop, leave room for full model names to wrap rather than hiding the level.
const PADDING = "py-2.5 xl:py-1 xl:tall:py-2.5";
const CELL = `whitespace-nowrap ${PADDING} pl-3 text-right tabular-nums`;
// Tokens need room: not on a phone, nor beside the map on a small computer
const WHEN_WIDE = "hidden sm:table-cell xl:hidden min-[1600px]:table-cell";

function Row({ candidate, isBest, isReference, isExtra }) {
  const { t, formats } = useTexts();
  const strengths = formats.list(candidate.strengths);
  const about = [candidate.creator, strengths && t("strongIn", { skills: strengths })].filter(Boolean).join(" · ");
  return (
    <tr
      title={about}
      className={`${isReference ? "" : "border-t border-line"} ${isExtra ? "hidden xl:tall:table-row" : ""}`}
    >
      <th scope="row" className={`${PADDING} text-left font-normal`}>
        <span className={`block leading-snug ${isBest ? "font-medium text-strong" : ""}`}>{candidate.model}</span>
        <span className="block text-[12px] leading-snug text-muted xl:hidden xl:tall:block">{about}</span>
      </th>
      <td className={CELL}>
        <span className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="hidden h-1 w-7 overflow-hidden rounded-full bg-strong/10 min-[1500px]:block xl:tall:w-9">
            <span className="meter block h-full" style={{ width: `${candidate.ability}%` }} />
          </span>
          <span className={`min-w-6 ${isBest ? "font-medium text-strong" : ""}`}>{candidate.ability}</span>
        </span>
      </td>
      <td className={CELL}>{formats.cost(candidate.cost_usd)}</td>
      <td className={`${CELL} ${WHEN_WIDE}`}>{formats.number(candidate.tokens.output)}</td>
      <td className={CELL}>{formats.time(candidate.seconds)}</td>
    </tr>
  );
}

export function Comparison({ advice }) {
  const { t } = useTexts();
  const { ranking, most_capable: mostCapable, source } = advice;
  const isListed = ranking.slice(0, ALWAYS_SHOWN).some((candidate) => candidate.id === mostCapable.id);

  // Keep the absolute reference even on short screens, but never show it twice.
  const choices = isListed ? ranking : ranking.filter((candidate) => candidate.id !== mostCapable.id);

  return (
    <section tabIndex={0} aria-label={t("compare")} className="card appear flex min-h-0 flex-col px-5 pb-4 pt-5 xl:overflow-y-auto xl:pb-2.5 xl:pt-4 xl:tall:pb-4 xl:tall:pt-5">
      <table className="w-full text-[13px]">
        <caption className="sr-only">{t("compare")}</caption>
        <thead>
          <tr className="text-[12px] text-muted">
            <th scope="col" className="pb-2.5 text-left text-[12px] font-normal xl:text-[13px]">{t("compare")}</th>
            <th scope="col" className="pb-2.5 pl-3 text-right font-normal">{t("ability")}</th>
            <th scope="col" className="pb-2.5 pl-3 text-right font-normal">{t("cost")}</th>
            <th scope="col" className={`pb-2.5 pl-3 text-right font-normal ${WHEN_WIDE}`}>{t("tokens")}</th>
            <th scope="col" className="pb-2.5 pl-3 text-right font-normal">{t("time")}</th>
          </tr>
        </thead>
        <tbody>
          {choices.map((candidate, index) => (
            <Row
              key={candidate.id}
              candidate={candidate}
              isBest={index === 0}
              isExtra={index >= ALWAYS_SHOWN}
            />
          ))}
        </tbody>
        {!isListed && (
          <tbody>
            <tr className="border-t border-dashed border-line-strong">
              <th scope="colgroup" colSpan={5} className="pb-0 pt-3 text-left text-[12px] font-normal text-muted xl:pt-2 xl:tall:pt-3">
                {t("forComparison")}
              </th>
            </tr>
            <Row candidate={mostCapable} isReference />
          </tbody>
        )}
      </table>
      <div className="mt-3 border-t border-line pt-3 xl:hidden">
        <Source source={source} note={t("estimates")} />
      </div>
    </section>
  );
}

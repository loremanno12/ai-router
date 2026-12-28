import { Trophy, Users } from "lucide-react";
import { useTexts } from "../texts.jsx";
import { Figure } from "./Figure.jsx";
import { VotesSource } from "./Source.jsx";

const PADDING = "py-2.5 xl:py-2 xl:tall:py-3";

/** Pictures and videos need models of their own: here people have voted, there are no prices. */
export function MediaCard({ media }) {
  const { t, formats } = useTexts();
  const [best] = media.ranking;
  return (
    <section className="card spotlight appear flex flex-1 flex-col p-5 xl:flex-none xl:px-6 xl:tall:py-6">
      <h2 className="text-[13px] text-muted">{t("media.best")}</h2>
      <div className="mt-1.5 xl:flex xl:flex-wrap xl:items-baseline xl:gap-x-4">
        <p className="text-[22px] font-semibold leading-tight tracking-tight text-strong xl:text-[clamp(1.75rem,2.5vw,2.625rem)] xl:tracking-[-0.03em]">
          {best.model}
        </p>
        <p className="mt-1 text-[13px] xl:mt-0 xl:text-[15px]">{best.creator}</p>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-2 xl:gap-3 xl:tall:mt-5">
        <Figure
          label={t("media.place")}
          icon={Trophy}
          value={t("media.placeValue", { place: best.place, total: media.total })}
          detail={t("media.placeDetail")}
        />
        <Figure
          label={t("media.votes")}
          icon={Users}
          value={formats.number(best.votes)}
          detail={t("media.votesDetail")}
        />
      </dl>
      <p className="mt-4 text-[13px] leading-relaxed xl:text-[14px]">{t("media.why")}</p>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted xl:text-[14px]">{t("media.price")}</p>
    </section>
  );
}

export function MediaRanking({ media }) {
  const { t, formats } = useTexts();
  return (
    <section className="card appear flex flex-col px-5 pb-4 pt-5 xl:max-h-full xl:overflow-y-auto xl:px-6 xl:pb-3 xl:pt-4 xl:tall:py-5">
      <table className="w-full text-[13px] xl:text-[14px]">
        <caption className="sr-only">{t("media.ranking")}</caption>
        <thead>
          <tr className="text-[12px] text-muted">
            <th scope="col" className="pb-2.5 text-left text-[13px] font-normal">{t("media.ranking")}</th>
            <th scope="col" className="hidden pb-2.5 pl-3 text-right font-normal sm:table-cell">{t("media.votes")}</th>
            <th scope="col" className="pb-2.5 pl-3 text-right font-normal">{t("media.place")}</th>
          </tr>
        </thead>
        <tbody>
          {media.ranking.map((row, index) => (
            <tr key={row.model} className="border-t border-line">
              <th scope="row" className={`${PADDING} text-left font-normal`}>
                <span className={`block leading-snug xl:mr-3 xl:inline ${index === 0 ? "font-medium text-strong" : ""}`}>{row.model}</span>
                <span className="block text-[12px] text-muted xl:inline">{row.creator}</span>
              </th>
              <td className={`hidden whitespace-nowrap ${PADDING} pl-3 text-right tabular-nums sm:table-cell`}>
                {formats.number(row.votes)}
              </td>
              <td className={`whitespace-nowrap ${PADDING} pl-3 text-right tabular-nums`}>
                {t("media.placeValue", { place: row.place, total: media.total })}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 border-t border-line pt-3 xl:hidden">
        <VotesSource source={media.source} />
      </div>
    </section>
  );
}

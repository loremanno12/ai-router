import { useTexts } from "../texts.jsx";

/** Credit for the catalog counts, also when the map is hidden or only media results are shown. */
export function CatalogCredit() {
  return (
    <a href="https://artificialanalysis.ai/" target="_blank" rel="noreferrer" className="rounded-inner underline underline-offset-2 hover:text-strong">
      Artificial Analysis
    </a>
  );
}

function Link({ source, address }) {
  return (
    <>
      <a
        href={source.url}
        target="_blank"
        rel="noreferrer"
        className="rounded-inner text-body underline underline-offset-4 hover:text-strong"
      >
        {source.name}
      </a>{" "}
      ({address}{address === "arena.ai" && (
        <>, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer" className="rounded-inner underline underline-offset-4 hover:text-strong">CC BY 4.0</a></>
      )})
    </>
  );
}

/** Where the numbers come from: both sources ask to be named, with a link, wherever they appear. */
export function Source({ source, note }) {
  const { t, formats } = useTexts();
  if (source.demo) return <p className="text-[12px] leading-relaxed text-warning">{t("demoSource")}</p>;
  return (
    <p className="text-[12px] leading-relaxed text-muted">
      {t("source")} <Link source={source} address="artificialanalysis.ai" />, {formats.date(source.fetched_at)}.{" "}
      {source.stale && <span className="text-warning">{t("staleData")} </span>}
      {t("votes")} <Link source={source.votes} address="arena.ai" />, {formats.date(source.votes.published)}.{" "}
      {note}
    </p>
  );
}

/** Pictures and videos are chosen only by the votes. */
export function VotesSource({ source }) {
  const { t, formats } = useTexts();
  if (source.demo) return <p className="text-[12px] leading-relaxed text-warning">{t("demoSource")}</p>;
  return (
    <p className="text-[12px] leading-relaxed text-muted">
      {t("votes")} <Link source={source} address="arena.ai" />, {formats.date(source.published)}.
    </p>
  );
}

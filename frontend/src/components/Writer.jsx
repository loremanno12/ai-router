import { useTexts } from "../texts.jsx";

const KEY_PAGE = "https://console.groq.com/keys";
const LINES = ["w-11/12", "w-full", "w-4/5", "w-2/3", "w-3/4"];

/** The card of the prompt while the remote model writes it: a second or two. */
export function Writing() {
  const { t } = useTexts();
  return (
    <section className="card flex min-h-[16rem] min-w-0 flex-1 flex-col p-4 sm:p-5 xl:p-6">
      <h2 className="text-[13px] text-muted">{t("betterPrompt")}</h2>
      <p role="status" className="mt-3 text-[14px] text-lavender">{t("writer.writing")}</p>
      <div aria-hidden="true" className="mt-4 animate-pulse space-y-3">
        {LINES.map((width) => (
          <div key={width} className={`h-3 rounded-full bg-strong/10 ${width}`} />
        ))}
      </div>
    </section>
  );
}

/** Under the prompt: who wrote it, why the program had to do it alone, or how to have it written again. */
export function Author({ writer, service: available, needsButton }) {
  const { t, formats } = useTexts();
  if (needsButton) {
    return (
      <p role="status" className="mt-auto pt-3 text-[12px] leading-relaxed text-lavender">
        {t("writer.changed", { button: t("advise"), service: writer?.service ?? available })}
      </p>
    );
  }
  if (!writer) return null;
  const { name, service, state, retry_at: retryAt } = writer;
  const problem = !name && t(`writer.problems.${state}`, { service, time: retryAt && formats.moment(retryAt) });
  if (!name && !problem) return null;
  return (
    <p className={`mt-auto pt-3 text-[12px] leading-relaxed ${name ? "text-muted" : "text-warning"}`}>
      {name ? t("writer.by", { name, service }) : problem}
    </p>
  );
}

/** In the settings: nothing to choose, only who writes and what leaves the computer. */
export function WriterInfo({ writer }) {
  const { t, formats } = useTexts();
  if (!writer) return null;
  const isOn = writer.state !== "off";
  const models = formats.names(writer.models);
  return (
    <section>
      <h3 className="mb-1.5 text-[13px] font-medium text-strong">{t("writer.title")}</h3>
      <p className="text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
        {t(isOn ? "writer.on" : "writer.off", { models, service: writer.service })}{" "}
        {!isOn && (
          <a href={KEY_PAGE} target="_blank" rel="noreferrer" className="rounded-inner text-lavender underline underline-offset-4">
            {t("writer.getKey")}
          </a>
        )}
      </p>
    </section>
  );
}

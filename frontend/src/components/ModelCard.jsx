import { BrainCircuit, Coins, Globe, Hash, KeyRound, Timer, TriangleAlert } from "lucide-react";
import { useTexts } from "../texts.jsx";
import { Figure } from "./Figure.jsx";

const KEY_PAGE = "https://artificialanalysis.ai/data-api";
const NOTE_ICONS = { needs_web: Globe };

/** A thin bar on wide screens; the mark shows the value that is needed. */
function Meter({ parts, mark }) {
  return (
    <span aria-hidden="true" className="relative mt-auto hidden pt-3 xl:block">
      <span className="flex h-1.5 gap-0.5 overflow-hidden rounded-full bg-strong/10">
        {parts.map(({ share, tone }) => (
          <span key={tone} className={`h-full transition-[width] duration-500 ease-out ${tone}`} style={{ width: `${share}%` }} />
        ))}
      </span>
      {mark !== undefined && (
        <span
          className="absolute bottom-[-3px] h-3 w-[2px] rounded-full bg-strong transition-[left] duration-500 ease-out"
          style={{ left: `calc(${mark}% - 1px)` }}
        />
      )}
    </span>
  );
}

export function ModelCard({ best, analysis, reasons, needed }) {
  const { t, lang, formats } = useTexts();
  const { tokens } = best;
  const notes = [...(analysis.vague ? ["vague"] : []), ...analysis.notes];
  const reasoningShare = (100 * tokens.reasoning) / Math.max(1, tokens.output);
  const uncertainTask = analysis.vague ? "unclearTask" : "generalTask";

  return (
    <section className="card spotlight appear flex flex-1 flex-col p-5 xl:flex-none xl:px-6 xl:tall:py-6">
      <h2 className="text-[13px] text-muted">{t("bestModel")}</h2>
      <div className="mt-1.5 xl:flex xl:flex-wrap xl:items-baseline xl:gap-x-4">
        <p className="text-[22px] font-semibold leading-tight tracking-tight text-strong xl:text-[clamp(1.75rem,2.5vw,2.625rem)] xl:tracking-[-0.03em]">
          {best.model}
        </p>
        <p className="mt-1 text-[13px] xl:mt-0 xl:text-[15px]">
          {best.creator}
          {best.strengths.length > 0 && (
            <span className="text-lavender"> · {t("strongIn", { skills: formats.list(best.strengths) })}</span>
          )}
        </p>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-2 xl:grid-cols-4 xl:gap-3 xl:tall:mt-5">
        <Figure
          label={t("ability")}
          icon={BrainCircuit}
          value={`${best.ability}/100`}
          detail={t("abilityIn", { skills: formats.list(analysis.skills) })}
        >
          <Meter parts={[{ share: best.ability, tone: "meter" }]} mark={needed} />
        </Figure>
        <Figure
          label={t("cost")}
          icon={Coins}
          value={formats.about(formats.cost(best.cost_usd))}
          detail={
            best.cost_usd === 0 ? t("freeDetail") : t("costDetail", { cost: formats.cost(best.cost_usd * 1000) })
          }
        />
        <Figure
          label={t("tokens")}
          icon={Hash}
          value={`≈ ${formats.number(tokens.output)}`}
          detail={
            tokens.reasoning === 0
              ? t("tokensAnswerOnly")
              : t("tokensDetail", {
                  reasoning: formats.number(tokens.reasoning),
                  answer: formats.number(tokens.answer),
                })
          }
        >
          {tokens.reasoning > 0 && (
            <Meter
              parts={[
                { share: reasoningShare, tone: "bg-primary" },
                { share: 100 - reasoningShare, tone: "bg-lavender" },
              ]}
            />
          )}
        </Figure>
        <Figure
          label={t("time")}
          icon={Timer}
          value={formats.about(formats.time(best.seconds))}
          detail={t("timeDetail")}
        />
      </dl>

      <ul className="mt-4 space-y-1.5 text-[13px] leading-relaxed xl:space-y-1 xl:text-[14px] xl:tall:space-y-1.5">
        {reasons.map(({ code, params }) => (
          <li key={code}>
            {t(`reasons.${code}`, {
              ...params,
              ...(params.times && { times: formats.number(params.times) }),
              task: analysis.uncertain ? t(uncertainTask) : analysis.label[lang],
              level: t(`levels.${analysis.level}`),
            })}
          </li>
        ))}
        {notes.map((note) => {
          const Icon = NOTE_ICONS[note] ?? TriangleAlert;
          return (
            <li key={note} className="flex gap-2 text-warning">
              <Icon className="mt-[3px] h-3.5 w-3.5 shrink-0" />
              {t(`notes.${note}`)}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Without the free key there is no data: say how to get it. */
export function SetupCard({ className = "p-5" }) {
  const { t } = useTexts();
  return (
    <section className={`card spotlight appear leading-relaxed ${className}`}>
      <h2 className="flex items-center gap-2 text-[14px] font-medium text-strong xl:text-[16px]">
        <KeyRound className="h-4 w-4 text-lavender" />
        {t("setup.title")}
      </h2>
      <p className="mt-2">{t("setup.intro")}</p>
      <ol className="mt-3 list-decimal space-y-1.5 pl-5 marker:text-muted">
        <li>
          <a
            href={KEY_PAGE}
            target="_blank"
            rel="noreferrer"
            className="rounded-inner text-lavender underline underline-offset-4"
          >
            {t("setup.step1")}
          </a>
        </li>
        <li className="[overflow-wrap:anywhere]">{t("setup.step2")}</li>
        <li>{t("setup.step3")}</li>
      </ol>
    </section>
  );
}

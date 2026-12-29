import { useTexts } from "../texts.jsx";
import { Comparison } from "./Comparison.jsx";
import { FailureCard } from "./FailureCard.jsx";
import { MediaCard, MediaRanking } from "./Media.jsx";
import { ModelCard, SetupCard } from "./ModelCard.jsx";
import { ModelMap } from "./ModelMap.jsx";
import { PromptCard } from "./PromptCard.jsx";
import { Source, VotesSource } from "./Source.jsx";
import { Arriving } from "./Writer.jsx";

/** Old answers stay readable but faded while the new one is on its way. */
const fade = ({ isOutdated, isWaiting }) =>
  `transition-opacity duration-200 ${isOutdated || isWaiting ? "opacity-60" : ""}`;

/** Under the box: the improved prompt. */
export function PromptSide({ advisor, onEdit }) {
  const { lang, t } = useTexts();
  const { result, improvement, writer } = advisor;
  if (!improvement) {
    if (!advisor.isWriting) return result ? null : <Placeholder className="order-3 xl:flex-1" />;
    return (
      <div className="order-3 flex min-w-0 flex-col xl:min-h-0 xl:flex-1">
        <Arriving title={t("betterPrompt")} note={t("writer.writing")} />
      </div>
    );
  }
  // While the request changes the advice is already about the new one, the prompt still about the old
  const { kind, label } = (result?.prompt === advisor.improvedRequest && result?.analysis) || {};
  const isFading = advisor.improvementChanged && !advisor.needsButton; // there the note must stay easy to read
  return (
    <div className={`order-3 flex min-w-0 flex-col xl:min-h-0 xl:flex-1 ${fade({ isOutdated: isFading })}`}>
      <PromptCard
        key={advisor.improvedRequest}
        improvement={improvement}
        writer={writer}
        service={advisor.status?.writer?.service}
        needsButton={advisor.needsButton}
        busy={advisor.improvementIsOutdated || (!writer && advisor.isWaiting)}
        promptChanged={advisor.improvementChanged && advisor.remaining >= 0}
        remaining={advisor.remaining}
        maxLength={advisor.maxLength}
        label={kind && label[lang]}
        details={advisor.details}
        onDetail={advisor.changeDetail}
        onUndo={advisor.undoCorrection}
        onAccept={advisor.acceptSuggestion}
        onEdit={onEdit}
      />
    </div>
  );
}

/** On the other side: the chosen model and how it compares with the rest. */
export function ModelSide({ advisor }) {
  const { t } = useTexts();
  const { result } = advisor;
  if (!result) {
    return (
      <>
        <Placeholder className="order-2" />
        <div aria-hidden="true" className="card hidden flex-1 animate-pulse xl:block" />
      </>
    );
  }

  const { analysis, improvement, advice, media, error } = result;
  const best = (advice ?? media)?.ranking[0];
  const needsKey = error?.code === "missing_api_key";
  const isStarting = error?.code === "starting";
  return (
    <>
      <p role="status" className="sr-only">
        {best ? `${t("bestModel")}: ${best.model}` : !isStarting && t("failed")}
      </p>
      <div className={`order-2 flex min-w-0 flex-col ${improvement ? "" : "md:col-span-2"} ${fade(advisor)}`}>
        {advice && (
          <ModelCard best={best} analysis={analysis} reasons={advice.reasons} needed={advice.needed_ability} />
        )}
        {media && <MediaCard media={media} />}
        {needsKey && <SetupCard />}
        {isStarting && <Arriving title={t("bestModel")} note={t("errors.starting")} />}
        {error && !needsKey && !isStarting && <FailureCard error={error} onRetry={advisor.submit} />}
      </div>
      {advice && (
        <div
          className={`order-4 min-w-0 md:col-span-2 xl:grid xl:min-h-0 xl:flex-1 xl:grid-cols-2 xl:gap-4 ${fade(advisor)}`}
        >
          <ModelMap
            models={advice.models}
            needed={advice.needed_ability}
            ranking={advice.ranking}
            className="hidden xl:flex"
          />
          <Comparison advice={advice} />
        </div>
      )}
      {media && (
        <div className={`order-4 min-w-0 md:col-span-2 xl:min-h-0 xl:flex-1 ${fade(advisor)}`}>
          <MediaRanking media={media} />
        </div>
      )}
      {advice && (
        <div className="order-5 -mt-1 hidden shrink-0 px-1 xl:block">
          <Source source={advice.source} note={t("estimatesShort")} />
        </div>
      )}
      {media && (
        <div className="order-5 -mt-1 hidden shrink-0 px-1 xl:block">
          <VotesSource source={media.source} />
        </div>
      )}
    </>
  );
}

/** Shape of the answer while waiting: it is seen only when the model has to be loaded. */
function Placeholder({ className }) {
  return (
    <div aria-hidden="true" className={`card animate-pulse space-y-4 p-5 ${className}`}>
      <div className="h-3 w-28 rounded-full bg-raised" />
      <div className="h-5 w-44 rounded-full bg-raised" />
      <div className="h-32 rounded-control bg-raised/70" />
    </div>
  );
}

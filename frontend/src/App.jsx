import { useRef, useState } from "react";
import { setAccessToken } from "./api.js";
import { BLANK } from "./blanks.js";
import { AccessGate } from "./components/AccessGate.jsx";
import { flushSync } from "react-dom";
import { Composer } from "./components/Composer.jsx";
import { Header } from "./components/Header.jsx";
import { Overview } from "./components/Overview.jsx";
import { ModelSide, PromptSide } from "./components/Results.jsx";
import { TextsProvider, useTexts } from "./texts.jsx";
import { useAdvisor } from "./useAdvisor.js";

const EXAMPLES = ["report", "prompt", "email", "site", "fix", "logo"];

// On a computer there are two columns as tall as the window. On a phone the columns dissolve
// and their cards follow one another, in the order given to each card
const COLUMN = "contents xl:flex xl:min-h-0 xl:min-w-0 xl:flex-col xl:gap-4";

export default function App() {
  const [session, setSession] = useState(0);
  const unlock = (token) => {
    setAccessToken(token);
    setSession((previous) => previous + 1);
  };
  return <Workspace key={session} onUnlock={unlock} attempted={session > 0} />;
}

function Workspace({ onUnlock, attempted }) {
  const advisor = useAdvisor();
  const field = useRef(null);
  const hasResult = advisor.result !== null || advisor.isWaiting;

  /** Brings the improved prompt into the box, with the first part to fill in already selected. */
  const editImproved = ({ prompt, added }) => {
    flushSync(() => advisor.changePrompt(prompt, { isImproved: true }));
    const from = added ? prompt.length - added.length : 0;
    const blank = BLANK.exec(prompt.slice(from));
    window.scrollTo({ top: 0 });
    field.current.focus();
    if (blank) field.current.setSelectionRange(from + blank.index, from + blank.index + blank[0].length);
  };

  if (advisor.status?.code === "unauthorized") {
    return (
      <TextsProvider lang={advisor.settings.lang}>
        <AccessGate onUnlock={onUnlock} attempted={attempted} />
      </TextsProvider>
    );
  }

  return (
    <TextsProvider lang={advisor.settings.lang}>
      <div className="flex min-h-dvh flex-col xl:h-dvh xl:min-h-[45rem]">
        <Header advisor={advisor} />
        <main className="mx-auto grid w-full max-w-4xl grid-cols-1 content-start gap-4 px-4 pb-[max(2.5rem,env(safe-area-inset-bottom))] sm:px-6 md:grid-cols-2 xl:min-h-0 xl:max-w-[120rem] xl:flex-1 xl:grid-cols-[5fr_7fr] xl:content-stretch xl:px-8 xl:pb-5">
          <div className={COLUMN}>
            <Spring isOpen={!hasResult} />
            <div className="order-1 min-w-0 md:col-span-2">
              <Intro isOpen={!advisor.hasStarted && !hasResult} />
              <Composer ref={field} advisor={advisor} isCompact={hasResult} />
              {!hasResult && <Examples onChoose={advisor.askAbout} />}
            </div>
            <Spring isOpen={!hasResult} className="order-2" />
            {hasResult && <PromptSide advisor={advisor} onEdit={editImproved} />}
          </div>
          <div className={COLUMN}>{hasResult ? <ModelSide advisor={advisor} /> : <Overview advisor={advisor} />}</div>
        </main>
      </div>
    </TextsProvider>
  );
}

/** Keeps the box in the middle of the column until the first answer, then lets it slide to the top. */
function Spring({ isOpen, className = "" }) {
  return (
    <div
      aria-hidden="true"
      className={`-mb-4 hidden transition-[flex-grow] duration-500 ease-out xl:block ${className}`}
      style={{ flexGrow: isOpen ? 1 : 0 }}
    />
  );
}

/** Title of the empty page: it folds away when the first answer arrives. */
function Intro({ isOpen }) {
  const { t } = useTexts();
  return (
    <div
      aria-hidden={!isOpen}
      className="grid transition-[grid-template-rows,opacity] duration-300 ease-out"
      style={{ gridTemplateRows: isOpen ? "1fr" : "0fr", opacity: isOpen ? 1 : 0 }}
    >
      <div className="overflow-hidden">
        <div className="px-2 pb-7 pt-10 text-center sm:pb-9 sm:pt-[14vh] xl:px-1 xl:pb-8 xl:pt-0 xl:text-left">
          <h2 className="headline text-balance pb-1 text-[28px] font-semibold leading-tight tracking-tight sm:text-[40px] xl:text-[clamp(2.5rem,3.4vw,3.75rem)] xl:leading-[1.06] xl:tracking-[-0.035em]">
            {t("title")}
          </h2>
          <p className="mx-auto mt-2 max-w-lg text-balance text-[15px] leading-relaxed sm:text-[16px] xl:mx-0 xl:mt-4 xl:text-[17px]">
            {t("subtitle")}
          </p>
        </div>
      </div>
    </div>
  );
}

function Examples({ onChoose }) {
  const { t } = useTexts();
  return (
    <div className="mt-4 flex flex-wrap justify-center gap-2 xl:justify-start">
      {EXAMPLES.map((name) => (
        <button
          key={name}
          type="button"
          title={t(`examples.${name}.prompt`)}
          onClick={() => onChoose(t(`examples.${name}.prompt`))}
          className="h-11 rounded-control border border-line bg-surface/70 px-3.5 sm:h-9 text-[13px] text-body transition-colors hover:border-line-strong hover:bg-raised hover:text-strong"
        >
          {t(`examples.${name}.label`)}
        </button>
      ))}
    </div>
  );
}

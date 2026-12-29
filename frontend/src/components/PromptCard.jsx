import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Copy, PencilLine, Undo2 } from "lucide-react";
import { BLANK } from "../blanks.js";
import { copyText } from "../clipboard.js";
import { useTexts } from "../texts.jsx";
import { Author } from "./Writer.jsx";

const TO_FILL_IN = new RegExp(`(${BLANK.source})`, "u");
// 44 px on a phone, as for the main button: easier to hit with a thumb
const ACTION = "flex h-11 items-center gap-1.5 rounded-control px-2 text-[13px] transition-colors hover:text-strong disabled:opacity-50 sm:h-9 sm:px-3";

export function PromptCard({ improvement, writer, service, needsButton, label, details, onDetail, onUndo, onAccept, onEdit, busy, promptChanged, remaining, maxLength }) {
  const { t } = useTexts();
  const { prompt, added, changed, incomplete, fields, corrections = [], suggestions = [] } = improvement;
  const own = prompt.slice(0, prompt.length - added.length);
  const tooLong = remaining < 0;
  const cursor = needsButton ? "disabled:cursor-not-allowed" : "disabled:cursor-wait";

  return (
    <section className="card appear flex min-h-0 min-w-0 flex-1 flex-col p-4 sm:p-5 xl:p-6">
      <div className="-mr-2 -mt-2 flex min-h-9 flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <h2 className="min-w-0 text-[13px] text-muted">
          {t("betterPrompt")}
          {label && <span className="text-body"> · {label}</span>}
        </h2>
        {changed && (
          <div className="ml-auto flex shrink-0 gap-1">
            {prompt.length <= maxLength && (
              <button
                type="button"
                disabled={busy}
                onClick={() => onEdit(improvement)}
                className={`${ACTION} ${cursor} hover:bg-raised`}
              >
                <PencilLine className="h-3.5 w-3.5" />
                {t("edit")}
              </button>
            )}
            <CopyButton key={prompt} text={prompt} disabled={busy} className={cursor} />
          </div>
        )}
      </div>

      {corrections.length > 0 && <Corrections items={corrections} onUndo={onUndo} disabled={busy} />}
      {suggestions.length > 0 && <Suggestions items={suggestions} onAccept={onAccept} disabled={busy} />}

      <div className="min-h-0 overflow-y-auto rounded-inner" tabIndex={0} role="region" aria-label={t("betterPrompt")}>
        {fields.length > 0 && (
          <details className="group mt-2" open>
            <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 text-[13px] leading-snug hover:text-strong sm:min-h-0">
              {t("fields")}
              <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0 -rotate-90 text-lavender transition-transform group-open:rotate-0" />
            </summary>
            <fieldset className="mt-2 grid min-w-0 gap-2 px-1 py-1 sm:grid-cols-2" disabled={promptChanged}>
              <legend className="sr-only">{t("fields")}</legend>
              {fields.map((field) => (
                <Detail
                  key={field.id}
                  field={field}
                  value={details[field.id] ?? field.value}
                  onChange={(value) => onDetail(field.id, value)}
                />
              ))}
            </fieldset>
          </details>
        )}
        {changed ? (
          <div
            data-preview="prompt"
            aria-busy={busy}
            className={`mt-3 whitespace-pre-wrap text-[14px] leading-relaxed text-strong [overflow-wrap:anywhere] xl:text-[15px] xl:leading-[1.65] ${busy ? "opacity-60" : ""}`}
          >
            {writer?.name ? <WithBlanks text={own} /> : own}
            {added && (
              <span className="text-lavender">
                <WithBlanks text={added} />
              </span>
            )}
          </div>
        ) : (
          !incomplete && (
            <p className="mt-3 flex items-center gap-2">
              <Check className="h-4 w-4 text-ok" />
              {t("promptIsFine")}
            </p>
          )
        )}
      </div>
      {(tooLong || incomplete) && (
        <p role="status" className="mt-auto pt-3 text-[13px] text-warning">
          {tooLong ? t("shorten", { count: -remaining }) : t("fillIn")}
        </p>
      )}
      <Author writer={writer} service={service} needsButton={needsButton} />
    </section>
  );
}

/** The text with the parts in square brackets, still to be filled in, easy to see. */
function WithBlanks({ text }) {
  return text.split(TO_FILL_IN).map((part, index) =>
    index % 2 ? (
      <mark key={index} className="rounded-[4px] bg-warning/15 px-0.5 text-warning">{part}</mark>
    ) : (
      part
    )
  );
}

/** What was corrected in the request. A click puts the word back, in case it was right. */
function Corrections({ items, onUndo, disabled }) {
  const { t } = useTexts();
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-0.5 text-[12px] text-muted">
      <span className="mr-1">{t("corrected")}</span>
      {items.map(({ from, to }) => {
        const label = t("undoCorrection", { from, to });
        return (
          <button
            key={`${from}-${to}`}
            type="button"
            disabled={disabled}
            onClick={() => onUndo(from)}
            title={label}
            aria-label={label}
            className="group flex min-h-9 items-center gap-1 rounded-control px-1.5 transition-colors hover:bg-raised disabled:cursor-wait sm:min-h-6"
          >
            <s className="decoration-muted/60">{from}</s>
            <span className="text-body group-hover:text-strong">{to}</span>
            <Undo2 aria-hidden="true" className="h-3 w-3 opacity-60 group-hover:text-lavender group-hover:opacity-100" />
          </button>
        );
      })}
    </div>
  );
}

/** Words that may be mistakes, or names the program does not know: they stay as they are until a click. */
function Suggestions({ items, onAccept, disabled }) {
  const { t } = useTexts();
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-3 text-[12px] text-muted">
      <span className="-mr-1">{t("toCheck")}</span>
      {items.map(({ from, to }) => (
        <span key={from} className="flex flex-wrap items-center">
          <span className="text-body">{from}</span>
          {to.map((meant) => {
            const label = t("acceptSuggestion", { from, to: meant });
            return (
              <button
                key={meant}
                type="button"
                disabled={disabled}
                onClick={() => onAccept(from, meant)}
                title={label}
                aria-label={label}
                className="ml-1.5 min-h-9 rounded-control border border-line px-2 text-lavender transition-colors hover:border-line-strong hover:bg-raised disabled:cursor-wait sm:min-h-6"
              >
                {meant}?
              </button>
            );
          })}
        </span>
      ))}
    </div>
  );
}

function Detail({ field, value, onChange }) {
  const { t } = useTexts();
  const Box = field.long ? "textarea" : "input";
  return (
    <label className={`detail min-w-0 ${field.long ? "sm:col-span-2" : ""}`}>
      <span className="flex items-center gap-1.5 text-[12px] leading-none text-muted">
        {field.essential && !value.trim() && (
          <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-warning" />
        )}
        {field.label}
      </span>
      <Box
        value={value}
        rows={field.long ? (value.includes("\n") || value.length > 60 ? 3 : 1) : undefined}
        placeholder={field.hint ? t("fieldExample", { hint: field.hint }) : t("fieldEmpty")}
        onChange={(event) => onChange(event.target.value)}
        className={`mt-1 block w-full resize-none bg-transparent text-[16px] leading-snug text-strong outline-none placeholder:text-muted focus-visible:ring-0 sm:text-[14px] ${field.long ? "overflow-auto whitespace-pre-wrap" : "truncate"}`}
      />
    </label>
  );
}

function CopyButton({ text, disabled, className }) {
  const { t } = useTexts();
  const [state, setState] = useState("copy");
  const timer = useRef();
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async () => {
    const ok = await copyText(text);
    setState(ok ? "copied" : "copyFailed");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("copy"), 2500);
  };

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={copy}
      className={`${ACTION} ${className} bg-primary/20 font-medium text-lavender hover:bg-primary/30`}
    >
      {state === "copied" ? <Check className="h-3.5 w-3.5 text-ok" /> : <Copy className="h-3.5 w-3.5" />}
      <span aria-live="polite">{t(state)}</span>
    </button>
  );
}

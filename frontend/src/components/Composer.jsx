import { forwardRef, useImperativeHandle, useLayoutEffect, useRef } from "react";
import { ArrowRight, Gem, LoaderCircle, PiggyBank, Scale } from "lucide-react";
import { useTexts } from "../texts.jsx";
import { PRIORITIES } from "../useAdvisor.js";
import { Choice } from "./Choice.jsx";

const PRIORITY_ICONS = { economy: PiggyBank, balanced: Scale, quality: Gem };
const NEAR_THE_LIMIT = 0.8;

/** The ref gives the text box, so that the page can move the cursor there. */
export const Composer = forwardRef(function Composer({ advisor, isCompact }, ref) {
  const { t, formats } = useTexts();
  const { prompt, maxLength, isWaiting } = advisor;
  const box = useRef(null);
  useImperativeHandle(ref, () => box.current);

  // The box grows with the text, up to the height set in its classes
  useLayoutEffect(() => {
    box.current.style.height = "auto";
    box.current.style.height = `${box.current.scrollHeight}px`;
  }, [prompt, isCompact]);

  const submit = (event) => {
    event.preventDefault();
    advisor.submit();
  };

  /** Enter sends and Shift+Enter starts a new line; on a touch screen Enter is only a new line. */
  const handleKeyDown = (event) => {
    if (event.key !== "Enter" || event.nativeEvent.isComposing || event.shiftKey) return;
    const hasKeyboard = window.matchMedia("(pointer: fine)").matches;
    if (hasKeyboard || event.ctrlKey || event.metaKey) submit(event);
  };

  return (
    <form
      onSubmit={submit}
      className="card composer p-2 sm:p-2.5 xl:p-3"
    >
      <textarea
        ref={box}
        rows={1}
        value={prompt}
        maxLength={maxLength}
        onChange={(event) => advisor.changePrompt(event.target.value)}
        onFocus={advisor.wake}
        onKeyDown={handleKeyDown}
        aria-label={t("promptLabel")}
        placeholder={t("promptPlaceholder")}
        className={`block max-h-[38dvh] w-full resize-none bg-transparent px-2.5 py-2 text-[16px] leading-relaxed text-strong outline-none placeholder:text-muted focus-visible:ring-0 sm:text-[15px] xl:text-[16px] ${
          isCompact ? "min-h-[2.75rem] xl:max-h-[26dvh] xl:min-h-[3.5rem] xl:tall:min-h-[7rem]" : "min-h-[5.5rem] xl:min-h-[9rem]"
        }`}
      />
      <div className="mt-1.5 flex items-center gap-2">
        <Choice
          name="priority"
          label={t("priority")}
          options={PRIORITIES.map((value) => ({
            value,
            label: t(`priorities.${value}`),
            hint: t(`priorityHints.${value}`),
            icon: PRIORITY_ICONS[value],
          }))}
          value={advisor.settings.priority}
          onChange={(priority) => advisor.changeSettings({ priority })}
          className="min-w-0 flex-1 sm:flex-none"
        />
        {maxLength - advisor.remaining > maxLength * NEAR_THE_LIMIT && (
          <span className="hidden text-[12px] tabular-nums text-muted sm:ml-auto sm:block">
            {formats.number(maxLength - advisor.remaining)} / {formats.number(maxLength)}
          </span>
        )}
        <button
          type="submit"
          disabled={!prompt.trim() || advisor.remaining < 0}
          aria-label={t("advise")}
          className="flex h-11 w-11 shrink-0 items-center justify-center gap-2 rounded-control text-[14px] font-medium text-white transition disabled:bg-raised disabled:text-muted enabled:cta sm:w-auto sm:px-5 sm:[&:nth-child(2)]:ml-auto"
        >
          <span className="hidden sm:inline">{t("advise")}</span>
          {isWaiting ? (
            <LoaderCircle className="h-[18px] w-[18px] animate-spin" />
          ) : (
            <ArrowRight className="h-[18px] w-[18px]" />
          )}
        </button>
      </div>
    </form>
  );
});

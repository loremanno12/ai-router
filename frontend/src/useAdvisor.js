import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "./api.js";

import { loadSettings, SETTINGS_KEY } from "./state/settings.js";
import { useStatus } from "./state/useStatus.js";
import { useWriter } from "./state/useWriter.js";
export { PRIORITIES } from "./state/settings.js";

const MAX_PROMPT_LENGTH = 12000;
const PAUSE_MS = 700; // after this pause in typing the advice follows the new text
const DETAIL_PAUSE_MS = 350;
const WRITING_PAUSE_MS = 1600; // the remote model has a daily limit: it waits for a longer pause
const ENOUGH_WORDS = 3; // but not while the first words are being written
const SLOW_MS = 250; // below this wait there is no point in showing a placeholder

/** Preserve details only while appending to the same task, never on clearing/replacing it. */
const isSameRequest = (one, other) => {
  const [next, previous] = [one, other].map((text) => text.trim().toLowerCase());
  return previous !== "" && (next === previous || (previous.split(/\s+/).length >= ENOUGH_WORDS && next.startsWith(previous)));
};

const fits = (text, details, maxLength) =>
  text.trim() !== "" && Object.values(details).reduce((total, value) => total + value.length, text.length) <= maxLength;

export function useAdvisor() {
  const { status, wake } = useStatus();
  const [settings, setSettings] = useState(loadSettings);
  const [prompt, setPrompt] = useState("");
  const [result, setResult] = useState(null); // the answer of the program plus the prompt it is about
  const [details, setDetails] = useState({}); // what was written in the fields beside the improved prompt
  const [isWaiting, setIsWaiting] = useState(false);
  const [hasStarted, setHasStarted] = useState(false);
  const maxLength = status?.max_prompt_length ?? MAX_PROMPT_LENGTH;
  const detailSize = Object.values(details).reduce((total, value) => total + value.length, 0);
  const remaining = maxLength - prompt.length - detailSize;
  const [creators, setCreators] = useState([]);
  const [overview, setOverview] = useState(null); // every model, for a typical request
  const writer = useWriter();
  const { stop: stopWriter, write: startWriter } = writer;
  // Before the first status it is not known whether there is a writer: the server answers anyway
  const hasWriter = status?.writer?.state !== "off";

  const asWritten = useRef([]); // words whose correction was undone
  const pending = useRef(null);
  const latestRequest = useRef(0); // answers to older requests are ignored
  const slowTimer = useRef();
  const pauseTimer = useRef();

  const cancelAdvice = useCallback(() => {
    latestRequest.current += 1;
    pending.current?.abort();
    pending.current = null;
    window.clearTimeout(slowTimer.current);
    window.clearTimeout(pauseTimer.current);
    setIsWaiting(false);
  }, []);

  const cancel = useCallback(() => {
    cancelAdvice();
    stopWriter();
  }, [cancelAdvice, stopWriter]);

  /** The prompt by the remote model: only the text matters, not the priority or the providers. */
  const write = (text, written, pauseMs = 0) => {
    if (!hasWriter || !fits(text, written, maxLength)) return;
    startWriter({ prompt: text, lang: settings.lang, details: written, keep: asWritten.current }, pauseMs);
  };

  const request = useCallback(
    async (text, { priority, creators: allowed, lang }, written) => {
      cancelAdvice();
      if (!fits(text, written, maxLength)) return;
      const number = latestRequest.current;
      const controller = new AbortController();
      pending.current = controller;
      slowTimer.current = window.setTimeout(() => setIsWaiting(true), SLOW_MS);
      const { data, error } = await ask("/api/advise", {
        prompt: text,
        priority,
        creators: allowed,
        ui_lang: lang,
        details: written,
        keep: asWritten.current,
      }, "POST", { signal: controller.signal });
      if (number !== latestRequest.current) return;
      pending.current = null;
      window.clearTimeout(slowTimer.current);
      setIsWaiting(false);
      setHasStarted(true);
      const validFields = data?.improvement?.fields;
      let accepted = written;
      if (Array.isArray(validFields) && !hasWriter) {
        const ids = new Set(validFields.map(({ id }) => id));
        if (Object.keys(written).some((id) => !ids.has(id))) {
          accepted = Object.fromEntries(Object.entries(written).filter(([id]) => ids.has(id)));
          setDetails(accepted);
        }
      }
      setResult({
        analysis: null, improvement: null, advice: null, media: null, error,
        ...data, prompt: text, details: accepted,
      });
    },
    [cancelAdvice, hasWriter, maxLength]
  );

  const hasAsked = result !== null || isWaiting;

  /** The text changed: from the second time on the advice follows by itself. */
  const changePrompt = (text, { isImproved = false } = {}) => {
    cancel();
    setPrompt(text);
    const isSame = isSameRequest(text, prompt);
    const kept = isSame ? details : {};
    if (!isSame && !isImproved) asWritten.current = [];
    setDetails(kept);
    if (!text.trim()) {
      setResult(null);
    } else if (hasAsked && text.trim().split(/\s+/).length >= ENOUGH_WORDS) {
      pauseTimer.current = window.setTimeout(() => request(text, settings, kept), PAUSE_MS);
      write(text, kept, WRITING_PAUSE_MS);
    }
  };

  /** A field was filled in: the improved prompt and the advice follow. */
  const changeDetail = (id, value) => {
    cancel();
    const next = { ...details, [id]: value };
    setDetails(next);
    pauseTimer.current = window.setTimeout(() => request(prompt, settings, next), DETAIL_PAUSE_MS);
    write(prompt, next, DETAIL_PAUSE_MS);
  };

  const submit = () => {
    request(prompt, settings, details);
    write(prompt, details);
  };

  /** A correction was wrong: the word stays as it was written. */
  const undoCorrection = (word) => {
    asWritten.current = [...asWritten.current, word];
    submit();
  };

  const changeSettings = (changes) => {
    const next = { ...settings, ...changes };
    setSettings(next);
    if (hasAsked) request(prompt, next, details);
  };

  /** A new request: nothing of the previous one is left. */
  const askAbout = (text) => {
    setPrompt(text);
    const empty = {};
    asWritten.current = [];
    setDetails(empty);
    request(text, settings, empty);
    write(text, empty);
  };

  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch {
      // Private window: the settings last as long as the page
    }
    document.documentElement.lang = settings.lang;
  }, [settings]);

  useEffect(() => cancel, [cancel]);

  // Providers come with the model data; the ones no longer there leave the filter
  const hasCatalog = Boolean(status?.catalog?.available);
  useEffect(() => {
    if (!hasCatalog) return;
    ask("/api/models").then(({ data }) => data && setOverview(data));
    ask("/api/creators").then(({ data }) => {
      if (!data) return;
      setCreators(data.creators);
      const names = new Set(data.creators.map((creator) => creator.name));
      setSettings((current) => {
        const known = current.creators.filter((name) => names.has(name));
        return known.length === current.creators.length ? current : { ...current, creators: known };
      });
    });
  }, [hasCatalog]);

  // What the remote model wrote for the text in the box or, while that changes, for the answer on the
  // page. The program's own version takes its place only when the model cannot write
  const latest = writer.written;
  const written = latest && [prompt, result?.prompt].includes(latest.prompt) ? latest : null;
  const improvement = written?.improvement ?? (writer.isWriting ? null : result?.improvement ?? null);
  const improved = written ?? result; // what the shown prompt is about

  return {
    status,
    wake,
    settings,
    changeSettings,
    creators,
    overview,
    prompt,
    changePrompt,
    maxLength,
    remaining,
    submit,
    askAbout,
    details,
    changeDetail,
    undoCorrection,
    result,
    improvement,
    writer: written?.writer ?? null,
    isWriting: writer.isWriting,
    isWaiting,
    hasStarted,
    isOutdated: result !== null && (result.prompt !== prompt || result.details !== details),
    improvedRequest: improved?.prompt,
    improvementChanged: improved !== null && improved.prompt !== prompt,
    improvementIsOutdated: writer.isWriting || improved?.prompt !== prompt || improved?.details !== details,
  };
}

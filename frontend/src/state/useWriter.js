import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../api.js";

const PATIENCE_MS = 25000; // the server gives up a little earlier and answers with its own version

/**
 * The prompt written by the remote model. It takes a second or two, so it travels on its own and the
 * advice does not wait for it. The server remembers what was written: filling in a detail or undoing
 * a correction does not start it again.
 */
export function useWriter() {
  const [written, setWritten] = useState(null); // the answer, with the prompt and the details it is about
  const [isWriting, setIsWriting] = useState(false);
  const pending = useRef(null);
  const timer = useRef();

  const stop = useCallback(() => {
    window.clearTimeout(timer.current);
    pending.current?.abort();
    pending.current = null;
    setIsWriting(false);
  }, []);

  const write = useCallback(
    ({ prompt, lang, details, keep, accept }, pauseMs = 0) => {
      stop();
      setIsWriting(true);
      timer.current = window.setTimeout(async () => {
        const controller = new AbortController();
        pending.current = controller;
        const { data } = await ask("/api/improve", { prompt, ui_lang: lang, details, keep, accept }, "POST", {
          signal: controller.signal,
          timeoutMs: PATIENCE_MS,
        });
        if (pending.current !== controller) return; // a newer request took its place
        pending.current = null;
        setWritten(data?.improvement ? { ...data, prompt, details } : null);
        setIsWriting(false);
      }, pauseMs);
    },
    [stop]
  );

  useEffect(() => stop, [stop]);

  return { written, isWriting, write, stop };
}

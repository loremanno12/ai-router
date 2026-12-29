import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../api.js";

const POLL_MS = 30000;
const POLL_WHILE_STARTING_MS = 1500;
const WAKE_AGAIN_MS = 60000;

/**
 * The state of the program: null until the first answer, { down: true } when it does not answer.
 * It is asked again every now and then; `check` asks at once, and more often while the data arrive.
 */
export function useStatus() {
  const [status, setStatus] = useState(null);
  const lastWake = useRef(0);
  const checkNow = useRef(null);
  const check = useCallback(() => checkNow.current?.(), []);

  /** The model that reads the prompts leaves the memory when idle: call it back early. */
  const wake = useCallback(() => {
    if (Date.now() - lastWake.current < WAKE_AGAIN_MS) return;
    lastWake.current = Date.now();
    ask("/api/wake", undefined, "POST");
  }, []);

  useEffect(() => {
    let timer;
    let stopped = false;
    let wasDown = false;

    const update = async () => {
      window.clearTimeout(timer);
      const { data, error } = await ask("/api/status");
      if (stopped) return;
      setStatus(data ?? { down: true, code: error.code });
      if (wasDown && data) {
        lastWake.current = 0;
        wake();
      }
      wasDown = !data;
      const isSettled = data && (data.catalog.available || data.catalog.error_code);
      if (!document.hidden) {
        timer = window.setTimeout(update, isSettled ? POLL_MS : POLL_WHILE_STARTING_MS);
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        window.clearTimeout(timer);
      } else {
        wake();
        update();
      }
    };

    checkNow.current = update;
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [wake]);

  return { status, wake, check };
}

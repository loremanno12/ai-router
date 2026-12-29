const MOSTLY_THE_SAME = 0.7; // share of the words that must still be there
const ENOUGH_WORDS = 3;

const wordsOf = (text) => text.trim().toLowerCase().split(/\s+/).filter(Boolean);

export const isSameText = (one, other) => (one ?? "").trim() === (other ?? "").trim();

/** Details survive a touch-up of the same request, not a new one. */
export function isSameRequest(one, other) {
  const [next, previous] = [wordsOf(one), wordsOf(other)];
  const kept = previous.filter((word) => next.includes(word)).length;
  return kept > 0 && kept >= Math.min(ENOUGH_WORDS, previous.length) && kept >= MOSTLY_THE_SAME * previous.length;
}

/** The prompt for this text was written by the remote model: the server remembers it and does not ask again. */
export const isWrittenByModel = (written, prompt) => Boolean(written?.writer.name) && isSameText(written.prompt, prompt);

/**
 * Which improved prompt the page shows, who wrote it, and whether the button is needed for a new one.
 *
 * What the remote model wrote stays on the page while the request changes: every writing uses one of the
 * few free requests of the day, so only the button asks for another. What the program composes costs
 * nothing and follows the text by itself.
 */
export function choosePrompt({ prompt, result, written, isWriting, service }) {
  const nothing = { shown: null, writer: null, needsButton: false };
  const isFinished = isSameText(result?.prompt, prompt) && result?.improvement?.finished;
  if (!written && !isWriting) return { ...nothing, shown: result };
  if (isFinished && !isWriting) return { ...nothing, shown: result }; // the text in the box is already a good prompt
  const isOld = !isSameText(written?.prompt, prompt);
  if (isWriting && isOld) return nothing;
  if (written.writer.name) return { shown: written, writer: written.writer, needsButton: isOld };
  if (!isOld) {
    const follows = result?.improvement && isSameText(result.prompt, prompt); // also what is written in the fields
    return { shown: follows ? result : written, writer: written.writer, needsButton: false };
  }
  const isReady = service?.state === "ready";
  return { shown: result, writer: isReady ? null : service ?? null, needsButton: isReady };
}

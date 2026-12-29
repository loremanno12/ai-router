import { test } from "node:test";
import assert from "node:assert/strict";
import { BLANK } from "../src/blanks.js";
import { choosePrompt, isSameRequest, isWrittenByModel } from "../src/state/shown.js";

const FIRST = "crea un sito per il mio ristorante";
const SECOND = "crea un sito per il mio ristorante a Milano";
const READY = { state: "ready", service: "Groq" };
const LIMITED = { state: "rate_limited", service: "Groq", retry_at: "2027-01-15T08:00:00+00:00" };

/** The answer of the program: it follows the text by itself. */
const advice = (prompt, { finished = false } = {}) => ({ prompt, improvement: { prompt: `${prompt} (programma)`, finished } });
/** The answer to the button: by the remote model or, with a reason, by the program. */
const byModel = (prompt) => ({ prompt, improvement: { prompt: `${prompt} (Groq)` }, writer: { ...READY, name: "Qwen" } });
const byProgram = (prompt, reason = LIMITED) => ({ ...advice(prompt), writer: { ...reason, name: null } });

const choose = (state) => choosePrompt({ result: null, written: null, isWriting: false, service: READY, ...state });

test("without a remote model the prompt follows the text", () => {
  const result = advice(SECOND);
  const service = { state: "off", service: "Groq" };
  assert.deepEqual(choose({ prompt: SECOND, result, service }), { shown: result, writer: null, needsButton: false });
});

test("while the model writes there is nothing to show yet", () => {
  assert.equal(choose({ prompt: FIRST, result: advice(FIRST), isWriting: true }).shown, null);
  assert.equal(choose({ prompt: SECOND, result: advice(SECOND), written: byModel(FIRST), isWriting: true }).shown, null);
});

test("what the model wrote stays while the request changes, and the button is needed", () => {
  const written = byModel(FIRST);
  assert.deepEqual(choose({ prompt: FIRST, result: advice(FIRST), written }), { shown: written, writer: written.writer, needsButton: false });
  assert.deepEqual(choose({ prompt: SECOND, result: advice(SECOND), written }), { shown: written, writer: written.writer, needsButton: true });
  assert.equal(choose({ prompt: `${FIRST} `, result: advice(FIRST), written }).needsButton, false, "a space is not a change");
});

test("a field being filled in keeps the prompt on the page", () => {
  const written = byModel(FIRST);
  assert.equal(choose({ prompt: FIRST, result: advice(FIRST), written, isWriting: true }).shown, written);
});

test("a prompt already improved does not need the button", () => {
  const result = advice(SECOND, { finished: true });
  assert.deepEqual(choose({ prompt: SECOND, result, written: byModel(FIRST) }), { shown: result, writer: null, needsButton: false });
});

test("when the model cannot write the program goes on alone and says why", () => {
  const [result, next, written] = [advice(FIRST), advice(SECOND), byProgram(FIRST)];
  assert.deepEqual(choose({ prompt: FIRST, result, written }), { shown: result, writer: written.writer, needsButton: false });
  assert.deepEqual(choose({ prompt: SECOND, result: next, written, service: LIMITED }), { shown: next, writer: LIMITED, needsButton: false });
  assert.deepEqual(choose({ prompt: SECOND, result: next, written }), { shown: next, writer: null, needsButton: true }, "it is back");
  assert.equal(choose({ prompt: FIRST, result: { prompt: FIRST, improvement: null }, written }).shown, written, "without advice");
});

test("only a prompt written by the model is asked again when a field changes", () => {
  assert.equal(isWrittenByModel(byModel(FIRST), FIRST), true);
  assert.equal(isWrittenByModel(byModel(FIRST), SECOND), false);
  assert.equal(isWrittenByModel(byProgram(FIRST), FIRST), false);
  assert.equal(isWrittenByModel(null, FIRST), false);
});

test("a touch-up keeps the details, another request does not", () => {
  assert.equal(isSameRequest(FIRST.slice(0, -1), FIRST), true);
  assert.equal(isSameRequest(SECOND, FIRST), true);
  assert.equal(isSameRequest(`Ciao, ${FIRST}`, FIRST), true);
  assert.equal(isSameRequest("scrivi una mail per le ferie", FIRST), false);
  assert.equal(isSameRequest("", FIRST), false);
  assert.equal(isSameRequest(FIRST, ""), false);
});

test("blanks have words in them", () => {
  assert.equal(BLANK.exec("Sito di [nome del locale], voti [8, 7, 9]")[0], "[nome del locale]");
  assert.equal(BLANK.exec("Media di [8, 7, 9, 6] e lista[0]"), null);
  assert.ok(BLANK.test("Entro [data (gg/mm)]") && BLANK.test("a [città]"));
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { ask, setAccessToken } from "../src/api.js";

function untilCancelled(path, { signal }) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) reject(signal.reason);
    else signal.addEventListener("abort", () => reject(signal.reason), { once: true });
  });
}

test("a superseded request releases its HTTP connection", async (t) => {
  t.mock.method(globalThis, "fetch", untilCancelled);
  const controller = new AbortController();
  const first = ask("/api/advise", { prompt: "prima" }, "POST", { signal: controller.signal });
  controller.abort();
  assert.equal((await first).error.code, "cancelled");
});

test("timeout and invalid JSON are distinct", async (t) => {
  const transport = t.mock.method(globalThis, "fetch", untilCancelled);
  assert.equal((await ask("/api/status", null, "GET", { timeoutMs: 5 })).error.code, "request_timeout");
  transport.mock.mockImplementation(async () => new Response("not JSON"));
  assert.equal((await ask("/api/status")).error.code, "internal_error");
});

test("access token goes only to the local API and is not persisted", async (t) => {
  setAccessToken("test-only");
  t.after(() => setAccessToken(""));
  const transport = t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  assert.deepEqual(await ask("/api/wake", null, "POST"), { data: null });
  const options = transport.mock.calls[0].arguments[1];
  assert.equal(options.headers["X-AI-Router-Token"], "test-only");
  assert.equal(options.redirect, "error");
  await assert.rejects(ask("https://example.test/api/status"));
  assert.equal(transport.mock.callCount(), 1);
});

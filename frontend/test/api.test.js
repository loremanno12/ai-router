import { test } from "node:test";
import assert from "node:assert/strict";
import { ask, setAccessToken } from "../src/api.js";

test("the access token can have any character: it travels as UTF-8", async () => {
  const original = globalThis.fetch;
  let sent;
  globalThis.fetch = async (_, { headers }) => {
    sent = new Headers(headers).get("X-AI-Router-Token"); // like a browser, it refuses what is not a byte
    return new Response("{}");
  };
  try {
    setAccessToken("caffè €5");
    assert.deepEqual(await ask("/api/status"), { data: {} });
    assert.equal(Buffer.from(sent, "latin1").toString("utf8"), "caffè €5");
  } finally {
    globalThis.fetch = original;
    setAccessToken("");
  }
});

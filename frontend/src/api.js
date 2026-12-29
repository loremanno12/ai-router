const TIMEOUT_MS = 90000;
let accessToken = "";

/** Un'intestazione porta solo byte: il codice viaggia in UTF-8, così può contenere anche «€». */
export function setAccessToken(token) {
  accessToken = String.fromCharCode(...new TextEncoder().encode(token));
}

/** JSON di una route locale. Il limite comprende anche la lettura del corpo della risposta. */
export async function ask(path, body, method = body ? "POST" : "GET", { signal, timeoutMs = TIMEOUT_MS } = {}) {
  if (!path.startsWith("/api/")) throw new Error("Expected a local API route");
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (accessToken) headers["X-AI-Router-Token"] = accessToken;

  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener("abort", abort, { once: true });
  if (signal?.aborted) abort();
  const timer = setTimeout(abort, timeoutMs);
  try {
    const response = await fetch(path, {
      method, headers, body: body && JSON.stringify(body), signal: controller.signal, redirect: "error",
    });
    if (response.status === 204) return { data: null };
    let data;
    try {
      data = await response.json();
    } catch (failure) {
      if (controller.signal.aborted) throw failure;
    }
    if (response.ok && data && typeof data === "object" && !Array.isArray(data)) return { data };
    return { error: data?.error ?? { code: "internal_error" } };
  } catch {
    if (signal?.aborted) return { error: { code: "cancelled" } };
    return { error: { code: controller.signal.aborted ? "request_timeout" : "server_unreachable" } };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}

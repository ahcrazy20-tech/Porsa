import { test } from "node:test";
import assert from "node:assert/strict";
import { askAi, askAiWithSearch, friendlyError } from "../../docs/js/ai.js";

const cfg = { provider: "gemini", keys: { gemini: "k" }, models: {} };
const ok = (text, extra = {}) => ({ ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text }] }, ...extra }] }) });
const fail = (status, message) => ({ ok: false, status, json: async () => ({ error: { message } }) });
const modelOfUrl = (u) => decodeURIComponent(u.split("/models/")[1].split(":")[0]);

test("search falls back to a free model on a free-tier 429", async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    const m = modelOfUrl(url), body = JSON.parse(init.body);
    calls.push([m, !!body.tools]);
    if (m === "gemini-3.5-flash") return fail(429, "Quota exceeded ... limit: 0, model: gemini-3.5-flash");
    return ok("رأي", { groundingMetadata: { groundingChunks: [{ web: { uri: "https://x.eg/a", title: "A" } }] } });
  };
  const r = await askAiWithSearch("sys", "q", { ...cfg, models: { gemini: "gemini-3.5-flash" } });
  assert.equal(r.model, "gemini-2.5-flash");
  assert.equal(r.sources.length, 1);
  assert.ok(!r.noSearch);
  assert.deepEqual(calls[0], ["gemini-3.5-flash", true]);
});

test("when grounding is blocked, the model analyzes headlines we fetched", async () => {
  globalThis.localStorage = { _d: {}, getItem(k) { return this._d[k] ?? null; }, setItem(k, v) { this._d[k] = String(v); } };
  let prompt = "", groundCalls = 0;
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    if (body.tools) { groundCalls++; return fail(429, "Quota exceeded limit: 0"); }
    prompt = body.contents[0].parts[0].text;
    return ok("تحليل");
  };
  const news = async () => [{ title: "CIB profit up", url: "https://news.google.com/a", source: "Reuters", date: "2026-12-01" }];
  const r = await askAiWithSearch("sys", "q", cfg, news);
  assert.equal(r.via, "news");
  assert.equal(r.sources.length, 1);
  assert.match(prompt, /CIB profit up/);
  assert.match(r.searchErr, /429/);
  const g1 = groundCalls;
  await askAiWithSearch("sys", "q", cfg, news);       // same day: grounding not retried
  assert.equal(groundCalls, g1);
  delete globalThis.localStorage;
});

test("search answers without search when no model can search, marked noSearch", async () => {
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    if (body.tools) return fail(429, "You exceeded your current quota");
    return ok("رأي عام");
  };
  const r = await askAiWithSearch("sys", "q", cfg);
  assert.equal(r.noSearch, true);
  assert.equal(r.sources.length, 0);
  assert.equal(r.text, "رأي عام");
});

test("a bad key is not retried on other models", async () => {
  let n = 0;
  globalThis.fetch = async () => { n++; return fail(400, "API key not valid. Please pass a valid API key."); };
  await assert.rejects(askAiWithSearch("sys", "q", cfg));
  assert.equal(n, 1);
});

test("plain ask falls back and says which model answered", async () => {
  globalThis.fetch = async (url) => modelOfUrl(url) === "gemini-2.5-flash" ? fail(404, "not found") : ok("تمام");
  const t = await askAi("sys", [{ role: "user", text: "hi" }], cfg);
  assert.match(t, /^تمام/);
  assert.match(t, /gemini-flash-latest/);
});

test("friendly errors are Arabic", () => {
  assert.match(friendlyError(429, "limit: 0"), /المجانية/);
  assert.match(friendlyError(429, "Resource exhausted"), /الحد/);
  assert.match(friendlyError(401, ""), /المفتاح/);
});

test("testGeminiSearch reports Google's reason when search is refused", async () => {
  const { testGeminiSearch } = await import("../../docs/js/ai.js");
  globalThis.fetch = async () => fail(429, "Grounding requires billing. limit: 0");
  const t = await testGeminiSearch(cfg);
  assert.equal(t.ok, false);
  assert.match(t.err, /429.*billing/);
  globalThis.fetch = async () => ok("12,000", { groundingMetadata: { groundingChunks: [{ web: { uri: "https://a.b" } }] } });
  assert.equal((await testGeminiSearch(cfg)).ok, true);
});

test("a hanging Groq or Gemini call times out and the search still answers", async () => {
  const { withTimeout } = await import("../../docs/js/ai.js");
  await assert.rejects(withTimeout(new Promise(() => {}), 20, "x"), (e) => e.status === 408);
  assert.equal(await withTimeout(Promise.resolve(5), 50), 5);
});

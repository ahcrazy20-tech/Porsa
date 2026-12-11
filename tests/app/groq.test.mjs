import { test } from "node:test";
import assert from "node:assert/strict";
import { groqSources, groqResearch } from "../../docs/js/groq.js";
import { askAiWithSearch } from "../../docs/js/ai.js";

test("groqSources collects tool result links and text links", () => {
  const s = groqSources({
    content: "CIB profit up (https://enterprise.press/x). 【1†L2】",
    executed_tools: [{ type: "browser.search", search_results: { results: [{ title: "A", url: "https://mubasher.info/a" }, { title: "bad", url: "http://x" }] } }],
  });
  assert.deepEqual(s.map((x) => x.url), ["https://mubasher.info/a", "https://enterprise.press/x"]);
});

test("groqResearch stops on a bad key and falls to the next model otherwise", async () => {
  let calls = [];
  globalThis.fetch = async (u, init) => { calls.push(JSON.parse(init.body).model); return { status: 401, json: async () => ({ error: { message: "Invalid API Key" } }) }; };
  await assert.rejects(groqResearch("gsk_x", "q"), /Groq/);
  assert.equal(calls.length, 1);
  calls = [];
  globalThis.fetch = async (u, init) => {
    const m = JSON.parse(init.body).model; calls.push(m);
    if (m === "openai/gpt-oss-120b") return { status: 429, json: async () => ({ error: { message: "rate" } }) };
    return { status: 200, json: async () => ({ choices: [{ message: { content: "1. news (https://a.eg/1)" } }] }) };
  };
  const r = await groqResearch("gsk_x", "q");
  assert.equal(r.model, "openai/gpt-oss-20b");
  assert.equal(r.sources[0].url, "https://a.eg/1");
});

test("Gemini analyzes Groq notes when Google Search is refused", async () => {
  let geminiPrompt = "";
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    if (url.includes("groq.com")) return { status: 200, json: async () => ({ choices: [{ message: { content: "1. ADRI profit up 20% (https://mubasher.info/n)" } }] }) };
    if (body.tools) return { ok: false, status: 429, json: async () => ({ error: { message: "limit: 0" } }) };
    geminiPrompt = body.contents[0].parts[0].text;
    return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: "تحليل" }] } }] }) };
  };
  const cfg = { provider: "gemini", keys: { gemini: "k", groq: "gsk_x" }, models: {} };
  const r = await askAiWithSearch("sys", "q\n\nقراءة البرنامج (للمقارنة في الآخر بس): x", cfg, async () => []);
  assert.equal(r.via, "groq");
  assert.match(geminiPrompt, /ADRI profit up/);
  assert.equal(r.sources[0].url, "https://mubasher.info/n");
});

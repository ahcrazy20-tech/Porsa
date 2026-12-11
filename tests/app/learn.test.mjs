// Lessons render, pattern drawings match the Python pattern list, and web-search answers are parsed.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { LESSONS, GLOSSARY, PATTERN_INFO, candleSvg } from "../../docs/js/learn.js";

test("every lesson renders to non-empty html", () => {
  for (const l of LESSONS) assert.ok(l.body().length > 100, l.id);
  assert.equal(new Set(LESSONS.map((l) => l.id)).size, LESSONS.length);
  assert.ok(GLOSSARY.length >= 30);
});

test("pattern drawings cover exactly the patterns the data job detects", () => {
  const py = readFileSync(new URL("../../porsa/patterns.py", import.meta.url), "utf8");
  const block = py.slice(py.indexOf("PATTERNS = {"), py.indexOf("}", py.indexOf("PATTERNS = {")));
  const codes = [...block.matchAll(/"(\w+)": \(/g)].map((m) => m[1]).sort();
  assert.deepEqual(Object.keys(PATTERN_INFO).sort(), codes);
  assert.match(candleSvg(PATTERN_INFO.hammer.draw), /<svg/);
});

test("gemini search answer: text + sources", async () => {
  globalThis.localStorage = { getItem: () => JSON.stringify({ provider: "gemini", keys: { gemini: "k" } }), setItem() {} };
  let sent;
  globalThis.fetch = async (url, opt) => {
    sent = JSON.parse(opt.body);
    return { ok: true, json: async () => ({ candidates: [{ content: { parts: [{ text: "رأي" }] },
      groundingMetadata: { groundingChunks: [{ web: { uri: "https://a.com/x", title: "a.com" } }, { web: { uri: "https://a.com/x", title: "dup" } }],
        searchEntryPoint: { renderedContent: "<div>s</div>" } } }] }) };
  };
  const { askAiWithSearch } = await import("../../docs/js/ai.js");
  const r = await askAiWithSearch("sys", "q");
  assert.deepEqual(sent.tools, [{ google_search: {} }]);
  assert.equal(r.text, "رأي");
  assert.deepEqual(r.sources, [{ title: "a.com", url: "https://a.com/x" }]);
  assert.equal(r.searchHtml, "<div>s</div>");
});

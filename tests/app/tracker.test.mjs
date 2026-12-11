import { test } from "node:test";
import assert from "node:assert/strict";
import { parseVerdict, addPrediction, forwardReturn, isHit, summarize, confBucket } from "../../docs/js/tracker.js";

test("parseVerdict reads and removes the machine line", () => {
  const v = parseVerdict("تحليل...\nده رأي من مصادر عامة.\n**VERDICT:** negative; CONFIDENCE: 62%");
  assert.equal(v.dir, "negative");
  assert.equal(v.conf, 62);
  assert.ok(!/VERDICT/.test(v.text));
});

test("parseVerdict falls back to Arabic words", () => {
  const v = parseVerdict("1) الخلاصة: الرأي: إيجابي بحذر، نسبة الثقة: 55%");
  assert.equal(v.dir, "positive");
  assert.equal(v.conf, 55);
  assert.equal(parseVerdict("مفيش حكم").dir, null);
});

test("addPrediction replaces same stock + day and ignores incomplete entries", () => {
  let l = addPrediction([], { kind: "stock", sym: "COMI", date: "2026-12-10", price: 100, dir: "positive", conf: 60 });
  l = addPrediction(l, { kind: "stock", sym: "COMI", date: "2026-12-10", price: 100, dir: "negative", conf: 50 });
  l = addPrediction(l, { kind: "stock", sym: "ETEL", date: "2026-12-10", price: 0, dir: "negative" });
  assert.equal(l.length, 1);
  assert.equal(l[0].dir, "negative");
});

test("forward returns, hits and summary vs always-up baseline", () => {
  const d = Array.from({ length: 30 }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);
  const c = d.map((_, i) => 100 + i);           // always rising
  const bars = { d, c };
  assert.equal(forwardReturn(bars, d[0], 5).toFixed(1), "5.0");
  assert.equal(forwardReturn(bars, d[28], 5), null);
  assert.equal(isHit("positive", 1, 5), true);
  assert.equal(isHit("neutral", 1.5, 5), true);
  assert.equal(isHit("neutral", 3, 5), false);
  const list = [
    { id: "a", kind: "stock", sym: "A", date: d[0], dir: "positive", conf: 70 },
    { id: "b", kind: "stock", sym: "A", date: d[1], dir: "negative", conf: 40 },
  ];
  const s = summarize(list, () => bars);
  assert.equal(s[5].n, 2);
  assert.equal(s[5].hits, 1);
  assert.equal(s[5].upShare, 1);
  assert.equal(s[5].buckets["65%+"].hits, 1);
  assert.equal(s[20].n, 2);
  assert.equal(confBucket(null), "?");
});

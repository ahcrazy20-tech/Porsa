// Plain-Arabic explanations and the AI context: no crashes on missing data, honest wording.
import test from "node:test";
import assert from "node:assert/strict";
import { rsiText, trendText, macdText, f5Checklist, rangeText, aiContext, AI_SYSTEM } from "../../docs/js/explain.js";
import { mdLite } from "../../docs/js/ai.js";

test("rsi bands", () => {
  assert.match(rsiText(85), /عالي جدًا/);
  assert.match(rsiText(72), /تشبع شراء/);
  assert.match(rsiText(55), /صحي/);
  assert.match(rsiText(20), /تشبع بيع/);
  assert.match(rsiText(null), /مفيش/);
});

test("trend and macd words", () => {
  assert.match(trendText("up"), /صاعد/);
  assert.match(macdText({ macd_hist: 0.2, macd_hist_prev: -0.1 }), /تقاطع لفوق/);
  assert.match(macdText({ macd_hist: -0.2, macd_hist_prev: -0.3 }), /بيتحسن/);
  assert.match(macdText({}), /مفيش/);
});

test("f5 checklist has 5 conditions and shows the breakout price", () => {
  const items = f5Checklist({ liquid_top50: true, liq_rank: 3, above_sma200: true, sma50_above_200: false,
    breakout: false, prior_high: 132, to_breakout_pct: 5.2, volume_ok: false, vol_ratio: 0.6, days: 55 });
  assert.equal(items.length, 5);
  assert.deepEqual(items.map((x) => x.ok), [true, true, false, false, false]);
  assert.match(items[3].text, /132/);
  assert.deepEqual(f5Checklist(null), []);
});

test("range sentence uses the past, with prices", () => {
  const t = rangeText({ p10: -8, p90: 12, up_pct: 55.6 }, 20, 100);
  assert.match(t, /في الماضي/);
  assert.match(t, /92/);
  assert.match(t, /112/);
});

test("ai context is JSON with the honesty notes, and the system prompt forbids inventing", () => {
  const doc = { symbol: "COMI", name: "CIB", date: "2026-12-10", close: 125.5, chg: {}, ind: { rsi: 48 },
    levels: {}, ranges: {}, score: { total: 25, trend: 10 }, f5: { signal: false },
    bars: { d: ["2026-12-09", "2026-12-10"], c: [126, 125.5] } };
  const j = JSON.parse(aiContext("stock", doc));
  assert.equal(j.symbol, "COMI");
  assert.match(j.score_note, /NO edge/);
  assert.deepEqual(j.last_20_closes.at(-1), ["2026-12-10", 125.5]);
  assert.match(AI_SYSTEM, /Never invent/);
});

test("mdLite escapes html", () => {
  const h = mdLite("**bold** <script>x</script>\n- a\n- b");
  assert.ok(!h.includes("<script>"));
  assert.match(h, /<b>bold<\/b>/);
  assert.match(h, /<ul><li>a<\/li><li>b<\/li><\/ul>/);
});

import { marketText, rsText } from "../../docs/js/explain.js";
test("market and relative strength texts", () => {
  assert.match(marketText({ above_sma200: false, dist_pct: -2.1, sma200_rising: true, regime: "mixed" }), /تحت.*متذبذب/);
  assert.match(rsText({ ret: 18.7, vs_egx30: 26.2, pctile: 98, days: 60 }), /أقوى الأسهم/);
  assert.equal(marketText(null), "");
});

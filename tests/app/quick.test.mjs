import { test } from "node:test";
import assert from "node:assert/strict";
import { combine, appVote, quickNumbers, strategyRows } from "../../docs/js/quick.js";

test("combine votes", () => {
  assert.equal(combine([{ dir: "positive" }, { dir: "positive" }, { dir: "neutral" }]).level, "up");
  assert.equal(combine([{ dir: "positive" }, { dir: "negative" }, { dir: "neutral" }]).level, "flat");
  assert.equal(combine([{ dir: "negative" }, { err: "x" }, { dir: "neutral" }]).level, "lean_down");
  assert.equal(combine([{ dir: "negative" }, { dir: "negative" }]).level, "down");
});

test("app votes only on a strategy with an edge", () => {
  const st = (id, verdict, sig) => ({ id, name: id, m20: { verdict }, me: [sig, 2, 0, null, null] });
  assert.equal(appVote({ strat: [st("F5", "edge", 1)] }).dir, "positive");
  assert.equal(appVote({ strat: [st("BBS", "none", 1), st("F5", "edge", 0)] }).dir, "neutral");
  assert.equal(appVote({ strat: [st("G6", "edge", 1)] }).dir, "neutral");     // G6 = F5 at one month: hidden
  assert.equal(appVote({ f5: { signal: true } }).dir, "positive");            // old files without strat
  assert.equal(appVote({}).dir, "neutral");
  assert.deepEqual(strategyRows({ strat: [st("BBS", "none", 0), st("F5", "edge", 1)] }).map((r) => r.id), ["F5", "BBS"]);
});

test("numbers follow the direction", () => {
  const fc = { stats: { 10: { p25: -4.8, p75: 7.5, up_pct: 54, dip_median: -5.4, n: 5000 } } };
  assert.match(quickNumbers(fc, "up").main, /\+7\.5%/);
  assert.match(quickNumbers(fc, "down").main, /-4\.8%/);
  assert.match(quickNumbers(fc, "flat").main, /-4\.8%.*\+7\.5%/);
  assert.equal(quickNumbers(null, "up"), null);
});

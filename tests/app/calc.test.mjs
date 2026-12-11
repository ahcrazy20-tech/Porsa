// Tests for the phone app's money math. Run: node --test tests/app/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  sideCost, sharesFor, costsFromFile, planBuy, planPortfolio, trackPosition, addTradingDays, mmfInterest, DEFAULT_COSTS,
} from "../../docs/js/calc.js";

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test("sideCost matches porsa/backtest._side_cost", () => {
  // 20,000 EGP: 0.166% + 2 EGP + max(0.005%, 1 EGP)
  near(sideCost(20000), 20000 * DEFAULT_COSTS.pct_per_side + 2 + 1);
  near(sideCost(100000), 100000 * DEFAULT_COSTS.pct_per_side + 2 + 5);
  assert.equal(sideCost(0), 0);
});

test("sharesFor never spends more than the budget", () => {
  for (const [budget, px] of [[10000, 7.485], [20000, 3.087], [1000, 49.9], [50, 100]]) {
    const n = sharesFor(budget, px);
    assert.ok(n * px + (n ? sideCost(n * px) : 0) <= budget);
    assert.ok((n + 1) * px + sideCost((n + 1) * px) > budget, "one more share must not fit");
  }
});

test("planBuy: stop loss includes slippage and both fees", () => {
  const s = { symbol: "X", close: 10, atr: 0.5, max_entry: 10.5, est_stop: 9, slippage_pct: 0.3 };
  const p = planBuy(s, 10000);
  assert.equal(p.shares, sharesFor(10000, 10.5));
  near(p.expFill, 10.03);
  assert.ok(p.lossAtStop > p.shares * (10.03 - 9));
  assert.ok(p.cashWorst <= 10000);
});

test("planPortfolio fills free slots by rank and keeps the rest as backups", () => {
  const sig = (sym, rank) => ({ symbol: sym, rank, close: 10, atr: 0.5, max_entry: 10.5, est_stop: 9, slippage_pct: 0.3 });
  const data = { strategy: { rules: { slots: 5 } }, heldSymbols: ["B"] };
  const plan = planPortfolio(100000, [sig("A", 1), sig("B", 2), sig("C", 3), sig("D", 4)], 3, data);
  assert.equal(plan.slot, 20000);
  assert.equal(plan.free, 2);
  assert.deepEqual(plan.buys.map((b) => b.signal.symbol), ["A", "C"]);
  assert.deepEqual(plan.backups.map((b) => b.signal.symbol), ["D"]);
  near(plan.idle, 100000 - 3 * 20000 - plan.buys[0].cashExpected - plan.buys[1].cashExpected);
});

test("trackPosition: trailing stop only rises and triggers a sell", () => {
  const q = { close: 11, atr: 0.5, dates: ["2026-01-01", "2026-01-04", "2026-01-05", "2026-01-06"], closes: [9, 10, 14, 11] };
  const pos = { symbol: "X", buy_date: "2026-01-04", buy_price: 10, shares: 100, atr_at_buy: 0.5 };
  const t = trackPosition(pos, q);
  near(t.initialStop, 9);
  assert.equal(t.highestClose, 14);       // the close before the buy (9) is ignored
  near(t.stop, 12);                       // 14 - 4 x 0.5
  assert.equal(t.daysHeld, 3);
  assert.equal(t.action, "sell_stop");    // last close 11 <= 12
});

test("trackPosition: new buy uses the initial stop", () => {
  const q = { close: 10, atr: 0.5, dates: ["2026-01-04"], closes: [10] };
  const t = trackPosition({ buy_date: "2026-01-05", buy_price: 10.2, shares: 10, atr_at_buy: 0.4 }, q);
  assert.equal(t.action, "new");
  near(t.stop, 10.2 - 0.8);
  assert.equal(t.pnl, null);
});

test("trackPosition: time exit after max_hold_days", () => {
  const dates = Array.from({ length: 125 }, (_, i) => `2026-${String(1 + Math.floor(i / 28)).padStart(2, "0")}-${String(1 + (i % 28)).padStart(2, "0")}`);
  const closes = dates.map((_, i) => 10 + i * 0.01);
  const t = trackPosition({ buy_date: dates[0], buy_price: 10, shares: 1, atr_at_buy: 0.1 }, { close: closes.at(-1), atr: 0.1, dates, closes });
  assert.equal(t.action, "sell_time");
});

test("addTradingDays skips Friday and Saturday", () => {
  assert.equal(addTradingDays("2026-12-10", 1), "2026-12-13"); // Thursday -> Sunday
  assert.equal(addTradingDays("2026-12-13", 5), "2026-12-20");
});

test("mmfInterest", () => {
  near(mmfInterest(100000, 18, 365), 18000);
});

test("costsFromFile reads percents from the daily file", () => {
  const c = costsFromFile({ pct_per_side: 0.175, fixed_egp: 2, fra_pct: 0.005, fra_min_egp: 1, slippage_liquid_pct: 0.3, slippage_thin_pct: 0.6 });
  near(c.pct_per_side, DEFAULT_COSTS.pct_per_side, 1e-9);
  near(c.fra_pct, DEFAULT_COSTS.fra_pct, 1e-12);
  near(sideCost(20000, c), sideCost(20000));
  near(planPortfolio(100000, [], 0, { costs: { pct_per_side: 0.175 } }).idle, 100000);
});

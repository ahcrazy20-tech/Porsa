// Pure calculations for the Porsa app (no DOM). Tested by tests/app/calc.test.mjs.
// Every money rule here mirrors porsa/config.py and porsa/research/engine.py.

// Fallback costs when the daily file has no "costs" block (Thndr fee page, 2026-12).
export const DEFAULT_COSTS = {
  pct_per_side: 0.001 + 0.0001 + 0.0001 + 0.00005 + 0.0005, // brokerage, EGX, MCDR, insurance, stamp
  fixed_egp: 2,
  fra_pct: 0.00005,
  fra_min_egp: 1,
  slippage_liquid_pct: 0.3,
  slippage_thin_pct: 0.6,
};

export const DEFAULT_RULES = {
  breakout_days: 55, stop_atr: 2, trail_atr: 4, max_hold_days: 120, slots: 5, max_gap_pct: 5,
};

/**
 * Costs from the daily file -> the fractions used here. In the file every *_pct
 * field is a percent (pct_per_side 0.166 = 0.166%); fixed_egp / fra_min_egp are EGP.
 */
export function costsFromFile(c) {
  if (!c) return { ...DEFAULT_COSTS };
  const out = { ...DEFAULT_COSTS };
  if (Number.isFinite(c.pct_per_side)) out.pct_per_side = c.pct_per_side / 100;
  if (Number.isFinite(c.fra_pct)) out.fra_pct = c.fra_pct / 100;
  for (const k of ["fixed_egp", "fra_min_egp", "slippage_liquid_pct", "slippage_thin_pct"]) {
    if (Number.isFinite(c[k])) out[k] = c[k];
  }
  return out;
}

/** Fees for one order (buy or sell) of `value` EGP. */
export function sideCost(value, costs = DEFAULT_COSTS) {
  if (!(value > 0)) return 0;
  return value * costs.pct_per_side + costs.fixed_egp + Math.max(value * costs.fra_pct, costs.fra_min_egp);
}

/**
 * How many shares fit in `budget` EGP at `price`, fees included.
 * Uses the worst price you agreed to pay, so the order never lacks cash.
 */
export function sharesFor(budget, price, costs = DEFAULT_COSTS) {
  if (!(budget > 0) || !(price > 0)) return 0;
  const net = budget - costs.fixed_egp - costs.fra_min_egp;
  let n = Math.floor(net / (price * (1 + costs.pct_per_side + costs.fra_pct)));
  while (n > 0 && n * price + sideCost(n * price, costs) > budget) n -= 1;
  return Math.max(n, 0);
}

/**
 * Plan one buy for a signal.
 * slot: EGP for this position. Returns shares, cash needed (worst case),
 * the expected fill (close + slippage), the estimated stop and the loss if it is hit.
 */
export function planBuy(signal, slot, rules = DEFAULT_RULES, costs = DEFAULT_COSTS) {
  const slip = (signal.slippage_pct ?? costs.slippage_liquid_pct) / 100;
  const maxEntry = signal.max_entry ?? signal.close * (1 + rules.max_gap_pct / 100);
  const shares = sharesFor(slot, maxEntry, costs);
  const expFill = signal.close * (1 + slip);
  const stop = signal.est_stop ?? signal.close - rules.stop_atr * signal.atr;
  const buyValue = shares * expFill;
  const buyFees = sideCost(buyValue, costs);
  const stopFill = stop * (1 - slip);                 // a stop sells at market, a bit lower
  const sellValue = shares * stopFill;
  const lossAtStop = buyValue + buyFees - (sellValue - sideCost(sellValue, costs));
  return {
    shares, maxEntry, expFill, stop,
    cashWorst: shares * maxEntry + sideCost(shares * maxEntry, costs),
    cashExpected: buyValue + buyFees,
    buyFees,
    lossAtStop,
    lossAtStopPct: buyValue > 0 ? (lossAtStop / (buyValue + buyFees)) * 100 : 0,
  };
}

/** Round-trip fees as a % of the trade, for an EGP amount. */
export function roundTripCostPct(value, slipPct, costs = DEFAULT_COSTS) {
  if (!(value > 0)) return 0;
  return ((sideCost(value, costs) * 2) / value) * 100 + 2 * slipPct;
}

/** Interest a money market fund pays on `amount` for `days` calendar days. */
export function mmfInterest(amount, ratePct, days) {
  return amount * (ratePct / 100) * (days / 365);
}

/**
 * Track a position the user bought by hand.
 * pos: {symbol, buy_date, buy_price, shares, atr_at_buy?}
 * quote: {close, atr, dates[], closes[]} from the daily file (may be missing).
 * Returns the current stop to type in Thndr and what to do.
 */
export function trackPosition(pos, quote, rules = DEFAULT_RULES, costs = DEFAULT_COSTS) {
  // Stop = buy price - 2 x ATR of the signal day. If the user didn't save that ATR, use today's.
  const atrBuy = Number(pos.atr_at_buy) || (quote ? quote.atr : NaN);
  const initialStop = pos.buy_price - rules.stop_atr * atrBuy;
  const out = { initialStop, stop: initialStop, highestClose: pos.buy_price, daysHeld: null,
    lastClose: null, lastDate: null, action: "no_data", pnl: null, pnlPct: null, daysLeft: null };
  if (!quote || !quote.dates || !quote.dates.length) return out;

  let hc = -Infinity;
  let days = 0;
  for (let i = 0; i < quote.dates.length; i++) {
    if (quote.dates[i] >= pos.buy_date && quote.closes[i] != null) {
      hc = Math.max(hc, quote.closes[i]);
      days += 1;
    }
  }
  const last = quote.closes[quote.closes.length - 1];
  out.lastClose = last;
  out.lastDate = quote.dates[quote.dates.length - 1];
  out.highestClose = Number.isFinite(hc) ? hc : pos.buy_price;
  const firstDate = quote.dates[0];
  // The file keeps ~130 bars. An older buy can't be fully tracked.
  out.historyComplete = pos.buy_date >= firstDate;
  out.daysHeld = days;
  out.daysLeft = Math.max(rules.max_hold_days - days, 0);
  const trail = out.highestClose - rules.trail_atr * quote.atr;
  out.stop = Math.max(Number.isFinite(initialStop) ? initialStop : -Infinity, trail);
  if (!Number.isFinite(out.stop)) out.stop = trail;

  const value = pos.shares * last;
  const paid = pos.shares * pos.buy_price + sideCost(pos.shares * pos.buy_price, costs);
  out.pnl = value - sideCost(value, costs) - paid;
  out.pnlPct = (out.pnl / paid) * 100;

  if (days === 0) {                                                 // no close since the buy yet: use the initial stop
    out.action = "new";
    out.pnl = null;
    out.pnlPct = null;
    if (Number.isFinite(initialStop)) out.stop = initialStop;
  } else if (days >= rules.max_hold_days) out.action = "sell_time";      // held long enough: sell at the next open
  else if (last <= out.stop) out.action = "sell_stop";            // closed under the stop: sell at the next open
  else out.action = "hold";
  return out;
}

/**
 * Add `n` EGX trading days (Sun-Thu) to an ISO date. Holidays are ignored,
 * so the result is an estimate.
 */
export function addTradingDays(iso, n) {
  const d = new Date(iso + "T12:00:00Z");
  let left = n;
  while (left > 0) {
    d.setUTCDate(d.getUTCDate() + 1);
    const wd = d.getUTCDay(); // 5 = Friday, 6 = Saturday
    if (wd !== 5 && wd !== 6) left -= 1;
  }
  return d.toISOString().slice(0, 10);
}

/**
 * Split the user's money the way the strategy does: equal slots.
 * capital: total money for the strategy; held: positions already open.
 * Returns the plan for the top free signals (backups after that) and the idle cash.
 */
export function planPortfolio(capital, signals, held, data) {
  const rules = { ...DEFAULT_RULES, ...(data?.strategy?.rules || {}) };
  const costs = costsFromFile(data?.costs);
  const slot = capital / rules.slots;
  const free = Math.max(rules.slots - held, 0);
  const heldSet = new Set(data?.heldSymbols || []);
  const fresh = (signals || []).filter((s) => !heldSet.has(s.symbol));
  const buys = [];
  const backups = [];
  let used = 0;
  for (const s of fresh) {
    const p = { signal: s, ...planBuy(s, slot, rules, costs) };
    if (buys.length < free && p.shares > 0) {
      buys.push(p);
      used += p.cashExpected;
    } else {
      backups.push(p);
    }
  }
  return { slot, free, buys, backups, idle: Math.max(capital - used - (rules.slots - free) * slot, 0) };
}

/** Simple per-trade outcome scenarios from the backtest stats, for `amount` EGP. */
export function tradeScenarios(amount, stats) {
  if (!stats) return null;
  const pct = (x) => (x == null ? null : (amount * x) / 100);
  return {
    winRate: stats.win_rate_pct,
    avgWin: pct(stats.avg_win_pct),
    avgLoss: pct(stats.avg_loss_pct),
    avgTrade: pct(stats.avg_ret_pct),
    median: pct(stats.median_ret_pct),
  };
}

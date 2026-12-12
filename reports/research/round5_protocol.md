# Round 5 protocol: can a selective subset reach a >=70% win rate?

Written and committed BEFORE any round 5 result was computed (2026-12-12).
AHMED asked for setups where our confidence is at least 70%. This file fixes
the rules, the tries and the pass criteria up front, so a lucky number cannot
be picked after the fact. Code: `porsa/research/round5.py`.

## Data and fills (honest)
- Panel as in phase 3b (`panel.build`): jumps back-adjusted, jump blackout, spikes flattened.
- Universe on signal day t: top 50 by 60-day median value, at least 1M EGP/day, no blackout.
- Buy at the CLOSE of t+1 (TradingView EGX open is fake). Skip if close(t+1) > close(t) * 1.05.
- Costs per side: `backtest._side_cost` on a 20,000 EGP order + slippage 0.3% (value >= 5M) or 0.6%.
- Stops are checked on the close and sold at the NEXT close. A take-profit is a resting
  limit order: filled at the target price (minus slippage) on the first day
  after entry whose HIGH reaches it. Same day as a stop signal: the target counts
  only if the high reached it (the stop sells next close otherwise).
- Win = net return after all costs > 0.

## Exit structures (4, fixed)
- H10: sell at the close 10 trading days after entry.
- H20: sell at the close 20 trading days after entry.
- T10: take profit +10%, stop = close below entry - 2 ATR, max 20 days.
- T5:  take profit +5%,  stop = close below entry - 2 ATR, max 20 days.
  (T5 is the classic "high win rate" shape; we report it to show whether a
  high win rate comes with a positive average or is a trap.)

## Signal sets (3, fixed)
- ALL: every universe stock-day (baseline).
- BO: 55-day breakout in an uptrend (F5/G6 entry: close > prior 55-day high,
  close > SMA200, SMA50 > SMA200).
- H52: first close at a 252-day closing high with 120-day momentum in the top 20% of the universe.

## Probability model (2 models, fixed)
Features (all known at the close of t): ret5, ret20, ret60, ret120, 120-day
return rank in universe, close / 55-day prior high, close/SMA20, close/SMA50,
close/SMA200, RSI14, RSI2, volume ratio (vol/20d avg), ATR%/price,
log value_med, market (EW50 daily) ret20 and close/SMA50 of the market,
breadth (share of top 100 above SMA50), USD/EGP 20-day change.
- M1: logistic regression (standardised features).
- M2: sklearn HistGradientBoostingClassifier (max_depth 3, 200 iterations, lr 0.05).
Label = win (net > 0) under each exit structure; one model per structure, trained on ALL signal set.

## Split (no reuse of the 2022-26 holdout for tuning)
- TRAIN: half A stocks (`panel.split_symbols`), signal dates 2016-01-01 .. 2021-12-31.
- TEST-B: half B stocks, 2016-2026 (never seen).
- TEST-A22: half A stocks, 2022-2026.
- The "confident" threshold is the 90th percentile of predicted probability on TRAIN
  (fixed there, then applied to the tests). Also reported: top 5% (95th pct).

## Pass criterion for a ">=70% setup" (all must hold in TEST-B)
1. win rate >= 70% in BOTH 2016-21 and 2022-26,
2. average net return per trade >= +1.0% in BOTH periods,
3. at least 100 trades in each period,
4. the same holds in TEST-A22 (win >= 70%, avg >= +1.0%).
Anything else is reported honestly as "not reached". A >=70% win rate with a
negative or tiny average is reported as a trap, not a pass.

## Tries counted
3 signal sets x 4 exits (raw rates) + 2 models x 4 exits x 2 thresholds = 28
numbers. No further tuning in this round; any new idea is round 6 with its own file.

## Addendum B (2026-12-12, written before any direction result): direction accuracy

AHMED clarified: he wants the per-stock forecast (up or down, and a range) to be
right about 70% of the time, not a 70% trade win rate. Part 1 above was
already run (result file round5_results.md); this part is new and fixed now.

- Target: direction of close(t+H) vs close(t), H = 5, 10, 20 trading days. Raw price, no costs.
- Universe: top 100 by 60-day median value, >= 1M EGP/day, no jump blackout, 2016+.
- Features: the same list as part 1.
- Direction model: HistGradientBoostingClassifier (max_depth 3, 200 iter, lr 0.05), one per H.
- Range model: HistGradientBoostingRegressor(loss="quantile") at q = 0.10, 0.50, 0.90 on the H-day return.
- Train: half A, 2016-2021. Tests: B 2016-21, B 2022-26, A 2022-26.
- Confident call: "up" if P(up) >= the 95th (or 90th) percentile on train, "down" if P(up) <= the
  5th (or 10th) percentile; otherwise "no clear call". So coverage is about 10% (or 20%) of stock-days.
- Reported: base rate (share of up moves), accuracy of confident calls (up and down separately),
  coverage, and for the range: share of outcomes inside the 10-90% band (target 80%) and its width.
- PASS: accuracy >= 70% on confident calls in all three tests, coverage >= 5%, and the
  accuracy beats "always say up" by >= 10 points. Tries: 3 horizons x 2 thresholds = 6.

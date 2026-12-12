# Round 7 protocol: position size by market volatility

Written and committed BEFORE any result (2026-12-12). AHMED picked ideas 1-3 of
the round 7 plan; only idea 1 needs a test (2 and 3 are app arithmetic).
Code: porsa/research/round7.py, engine.Rules.vol_target.

- Market volatility on day t = std of the last 20 daily returns of the EW50 index
  (equal-weight top 50 liquid, daily rebalanced), annualised (x sqrt(250)). Known at the close of t.
- Target = median of that volatility over 2016-2021 (dev), fixed once.
- New position size = normal size (equity / slots) x clip(target / vol on the signal day, 0.25, 1.0).
  No leverage: it only buys LESS when the market is wild. Open positions are not resized.
  Money not invested sits in the money market fund (same as compare.py).
- Strategies: F5 and G6 exactly as in compare.py (5 slots, fill at next close, idle = mmf).
- Periods: 2016-2021 and 2022-2026 (the latter already seen for F5/G6 entries, not for this rule).
- Reported: CAGR, max drawdown, Sharpe (daily, annualised, vs 0), worst month.
- PASS (per strategy): Sharpe higher AND max drawdown smaller in BOTH periods, and CAGR in
  2022-26 not more than 3 points/year below the normal version. Tries: 2 strategies x 1 rule.

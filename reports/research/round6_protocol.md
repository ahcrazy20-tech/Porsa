# Round 6 protocol: CIB GDR in London, rolling range calibration, Egypt calendar

Written and committed BEFORE any round 6 result (2026-12-12). AHMED picked these
three ideas from the round 6 ideas doc. Dev = 2016-2021, test = 2022-2026.
Nothing is tuned on the test years. Code: porsa/research/round6.py.

## A. CIB GDR (London) after the EGX close
Data: daily bars of the CIB GDR (TradingView, LSIN:CBKD, else LSE:CBKD), USD.
1 GDR = 1 COMI share. EGX closes 14:30 Cairo; London trades about 4 more hours.
- For EGX day t: G(t) = GDR close on the latest London date strictly before date(t)
  (always known before EGX opens on day t).
- Premium after EGX day t: P_t = ln G(t+1) - ln(COMI_close_t / USDEGP_t).
- Signal S_t = P_t - median(P over the previous 60 EGX days).
- Days with |USDEGP change| > 3% are dropped (devaluation days).
- Targets on EGX day t+1 (close to close): COMI return, EGX30 return, EW50 (equal-weight
  top 50 liquid) return.
- Reported per period: correlation(S_t, target), and direction accuracy on "strong" days
  (|S_t| above the 80th percentile of |S| in dev), sign(S) vs sign(target).
- PASS (per target): test correlation >= 0.10 AND strong-day accuracy >= 60% in BOTH dev and test.
  Tries: 3 targets.

## B. Rolling (conformal) calibration of the range
Base model: round 5 quantile models (q10, q90), trained on half A 2016-21.
On each test set (half B 2022-26, half A 2022-26), per horizon H in 5/10/20:
- conformity score of a matured case: s = max(q10 - y, y - q90).
- band on day t = [q10 - c_t, q90 + c_t], c_t = 80th percentile of s over all cases whose
  outcome was known by day t (signal date <= t - H) within the last 60 trading days.
- PASS: coverage 78-82% for every horizon in both test sets, with median width at most
  25% wider than the raw band. Then the app switches to the calibrated band.
Tries: 1 method.

## C. Egypt calendar
Day types (from the trading calendar and fixed Hijri-date tables in the code):
Ramadan days, the last trading day before a holiday break (gap > 3 calendar days),
the first trading day after it, and turn of month (last day + first 3 days).
- Measured on EW50 daily return: mean (t-stat vs other days) and mean |return| ratio vs other days.
- PASS (return effect): same sign and |t| >= 2 in both dev and test.
- PASS (volatility effect): |return| ratio >= 1.15 (or <= 0.87) in both periods.
  A passed volatility effect may scale the range on those days.
Tries: 4 day types x 2 effects = 8.

## Addendum D (2026-12-12, written before running): up/down balance of the range
AHMED asked whether the range can say how likely up vs down is.
- Shape of the raw band (round 5 quantile models, trained on half A 2016-21):
  skew = (q90 + q10) / (q90 - q10)   (> 0 = more room up than down).
- Quintile cut points of skew are fixed on the training data. On each test set
  (half B 2022-26, half A 2022-26) and each H in 5/10/20 we report, per quintile:
  share of real moves that ended up (> 0), mean move, and the mean of P(up) from
  the round 5 direction classifier.
- PASS (per H): share up in the top quintile minus the bottom quintile >= 5 points
  AND mean move spread >= +1 point, in BOTH test sets.
- If it passes, the app may show the measured "rose N% of the time" for the
  stock's quintile. If not, the app shows the band's up/down room only, with
  a plain note that it does not predict direction. Tries: 3 horizons.

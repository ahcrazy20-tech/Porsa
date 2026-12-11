# App data files

- `sample.json`: demo data built from the backtest (as of 2026-09-20), shown with a warning until the real file exists.
- `latest.json`: written by the daily job after every trading day. The app reads it from
  `https://raw.githubusercontent.com/ahcrazy20-tech/Porsa/main/docs/data/latest.json`, so it updates without a new Pages deploy.

## latest.json, schema_version 1

| key | meaning |
|---|---|
| `schema_version` | 1 |
| `sample` | optional, `true` only in sample.json |
| `generated_at` | ISO time (UTC) the file was written |
| `data_date` | date of the last close used |
| `strategy.id` | `F5_mmf` |
| `strategy.rules` | `breakout_days, stop_atr, trail_atr, max_hold_days, slots, max_gap_pct` |
| `strategy.stats` | backtest: `period, trades, win_rate_pct, avg_ret_pct, median_ret_pct, avg_win_pct, avg_loss_pct, avg_days, cagr_pct, max_dd_pct, egx30_cagr_pct` |
| `costs` | optional: `pct_per_side` (0.175), `fra_pct` (0.005), `slippage_liquid_pct` (0.3), `slippage_thin_pct` (0.6) are all **percent**; `fixed_egp` (2) and `fra_min_egp` (1) are EGP. The app has the same defaults. |
| `cash_rate_pct` | yearly rate the money market fund is assumed to pay (CBE rate − spread) |
| `signals[]` | today's new signals, best first: `symbol, name, signal_date, close, atr, max_entry (close × 1.05), est_stop (close − 2 ATR), ret120_pct, value_med_egp, slippage_pct, rank` |
| `orders` | optional: `buy[] {symbol, rank, max_entry, est_stop, backup}`, `sell[] {symbol, reason}` for the paper portfolio at the next open |
| `quotes{SYMBOL}` | `close, atr, dates[], closes[]` (last ~130 bars) for the 50 most liquid stocks plus anything held or signalled |
| `paper` | `start_date, start_equity, equity, cash, positions[], closed[], equity_curve[] {date, equity, egx30, cash}, summary {return_pct, egx30_return_pct, trades, win_rate_pct, realized_pnl}` |
| `paper.positions[]` | `symbol, signal_date, entry_date, entry, shares, initial_stop, stop (current trailing), highest_close, days_held, last_close, unrealized_pct` |
| `paper.closed[]` | `symbol, entry_date, exit_date, entry, exit, reason, ret_pct, pnl` |

Missing optional keys are fine: the app skips what it can't show.

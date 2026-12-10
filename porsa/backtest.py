"""Phase 3: backtest the phase 2 score on the stored history.

Rules (all chosen to avoid fooling ourselves):
- No look-ahead. The score for day t uses only bars up to day t, computed
  with the same indicator code as `analyze` (a test checks they match).
- Entry at the OPEN of the next day (t+1): you see the report in the evening
  and buy the next morning. If that open is already at/above the target or
  at/below the stop, there is no trade.
- Exit: stop or target, checked bar by bar. If one bar touches both, we
  assume the stop came first (worst case). A gap through the stop exits at
  the open (worse than the stop). No hit after MAX_HOLD_DAYS -> exit at close.
- Real Thndr + exchange costs on both sides, plus slippage by liquidity.
- Liquidity is measured on the signal day, not today, so stocks that were
  liquid back then count, and stocks that were thin back then don't.
- Price jumps (probably unadjusted bonus shares) split a stock's history into
  separate pieces. Indicators restart after each jump and no trade is
  allowed to cross one.
- Baseline: the same entry/exit rules on every eligible day, whatever the
  score. Egyptian stocks went up a lot in EGP because the pound lost value,
  so "it made money" means nothing. The score has an edge only if it beats
  the baseline, in both the in-sample and the out-of-sample period.

Known limit: the symbol list is today's listed stocks only. Stocks that were
delisted (often after falling) are missing, which flatters every result.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from . import config, indicators, storage

# ---------- score for every bar (vectorized copy of scoring.score_stock) ----------


def _sr_history(d: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Nearest support/resistance for every bar, same as calling
    indicators.support_resistance on df[:t+1] for each t."""
    k, lookback = config.SR_SWING_BARS, config.SR_LOOKBACK
    sh, sl = indicators.swing_points(d, k)   # centered: bar j is known at j+k
    sh, sl = sh.to_numpy(), sl.to_numpy()
    close = d["close"].to_numpy()
    gap = config.SR_MIN_GAP_ATR * d["atr"].to_numpy()
    n = len(d)
    sup = np.full(n, np.nan)
    res = np.full(n, np.nan)
    for t in range(n):
        ws = max(0, t - lookback + 1)
        if t - ws + 1 < 2 * k + 1:
            continue
        lo, hi = ws + k, t - k + 1          # swing points confirmed inside the window
        lv = np.concatenate([sh[lo:hi], sl[lo:hi]])
        lv = lv[~np.isnan(lv)]
        if lv.size == 0 or np.isnan(gap[t]):
            continue
        below = lv[lv < close[t] - gap[t]]
        above = lv[lv > close[t] + gap[t]]
        if below.size:
            sup[t] = below.max()
        if above.size:
            res[t] = above.min()
    return sup, res


def score_history(df: pd.DataFrame) -> pd.DataFrame:
    """Score, stop, target and R:R for every bar of one price history.
    Row t equals scoring.score_stock(df.iloc[:t+1]) (NaN score where that
    returns None)."""
    d = indicators.add_indicators(df).reset_index(drop=True)
    c = d["close"]
    s20, s50, s200 = d["sma20"], d["sma50"], d["sma200"]

    # trend
    trend = (c > s20) * 5.0 + (c > s50) * 10.0 + (s50 > s50.shift(10)) * 5.0
    trend += np.where(s200.notna(), (s50 > s200) * 10.0, (s20 > s50) * 5.0)

    # momentum (RSI)
    r = d["rsi"]
    momentum = np.select(
        [(r >= 50) & (r < 65), (r >= 65) & (r < 70), (r >= 40) & (r < 50),
         (r >= 70) & (r < 80), (r >= 30) & (r < 40)],
        [20, 14, 10, 6, 4], default=0).astype(float)

    # MACD
    h = d["macd_hist"]
    fresh = (h.shift(1) <= 0).astype(float).rolling(5, min_periods=1).max() > 0
    macd_pts = (h > 0) * 8.0 + (h > h.shift(1)) * 6.0 + (d["macd"] > 0) * 3.0 \
        + (fresh & (h > 0)) * 3.0
    idx = np.arange(len(d))
    macd_pts = np.where(h.notna() & (idx >= 5), macd_pts, 0.0)

    # volume
    up = c > c.shift(1)
    vr = d["vol_ratio"]
    volume = np.select([up & (vr >= 1.5), up & (vr >= 1.0), ~up & (vr >= 1.5)],
                       [15, 10, 0], default=5).astype(float)
    volume = np.where(vr.notna(), volume, 0.0)

    # trade levels (same formulas as scoring.trade_levels)
    a = d["atr"].to_numpy()
    sup, res = _sr_history(d)
    cl = c.to_numpy()
    raw_risk = np.where(np.isnan(sup), config.SL_MAX_ATR * a,
                        cl - (sup - config.SL_ATR_BUFFER * a))
    risk = np.minimum(np.maximum(raw_risk, config.SL_MIN_ATR * a), config.SL_MAX_ATR * a)
    target = np.where(np.isnan(res), cl + config.TARGET_ATR * a,
                      np.minimum(res, cl + config.TARGET_MAX_ATR * a))
    with np.errstate(invalid="ignore", divide="ignore"):
        rr = np.where(risk > 0, (target - cl) / risk, np.nan)

    # setup
    setup = np.select([rr >= 2, rr >= 1.5, rr >= 1], [15, 10, 5], default=0).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        chasing = (s20.notna().to_numpy() & (a > 0) & ((cl - s20.to_numpy()) / a > 3))
    setup = np.maximum(setup - chasing * 5.0, 0.0)

    score = trend.to_numpy() + momentum + macd_pts + volume + setup
    valid = (idx >= 29) & ~np.isnan(a) & (a > 0)
    value_med = d["value_egp"].rolling(config.LIQUIDITY_BARS, min_periods=1).median()
    return pd.DataFrame({
        "date": d["date"], "open": d["open"], "high": d["high"], "low": d["low"],
        "close": cl, "volume": d["volume"],
        "score": np.where(valid, score, np.nan),
        "stop": cl - risk, "target": target, "rr": np.where(valid, rr, np.nan),
        "value_med": value_med.to_numpy(), "bar_no": idx + 1,
    })


# ---------- history pieces ----------


def segments(conn, symbol: str) -> list[pd.DataFrame]:
    """Full history split at every price_jump day (the jump day starts a new
    piece). Each piece is on one price scale."""
    df = storage.load_prices(conn, symbol)
    if df.empty:
        return []
    jumps = [date.fromisoformat(r[0]) for r in conn.execute(
        "SELECT date FROM data_issues WHERE symbol = ? AND issue = 'price_jump' "
        "AND date IS NOT NULL ORDER BY date", (symbol,))]
    cuts = [0] + [int(np.searchsorted(df["date"].to_numpy(), j)) for j in jumps] + [len(df)]
    return [df.iloc[a:b].reset_index(drop=True) for a, b in zip(cuts, cuts[1:]) if b > a]


# ---------- trade simulation ----------


def _side_cost(value: np.ndarray) -> np.ndarray:
    return value * config.COST_PCT_PER_SIDE + config.COST_FIXED_EGP \
        + np.maximum(value * config.FRA_PCT, config.FRA_MIN_EGP)


def simulate(h: pd.DataFrame, entries: np.ndarray, last_piece: bool) -> pd.DataFrame:
    """Simulate a trade for each signal bar index in `entries` (signal at the
    close of t, buy at the open of t+1). Returns one row per trade taken."""
    o, hi, lo, cl = (h[x].to_numpy() for x in ("open", "high", "low", "close"))
    vol = h["volume"].to_numpy()
    n = len(h)
    out = []
    for t in entries:
        e = t + 1
        if e >= n:
            continue
        stop, target = h.at[t, "stop"], h.at[t, "target"]
        if vol[e] <= 0 or o[e] <= stop or o[e] >= target:
            continue                          # no fill / already past a level
        slip = config.SLIPPAGE_LIQUID if h.at[t, "value_med"] >= config.SLIPPAGE_LIQUID_EGP \
            else config.SLIPPAGE_THIN
        exit_px = reason = None
        last = min(e + config.MAX_HOLD_DAYS, n) - 1
        for k in range(e, last + 1):
            if k > e and o[k] <= stop:
                exit_px, reason = o[k], "stop"
            elif k > e and o[k] >= target:
                exit_px, reason = o[k], "target"
            elif lo[k] <= stop:
                exit_px, reason = stop, "stop"
            elif hi[k] >= target:
                exit_px, reason = target, "target"
            if reason:
                break
        if reason is None:
            if last - e + 1 < config.MAX_HOLD_DAYS:
                if last_piece:
                    continue                  # trade still open today: no result yet
                reason = "jump_cut"           # history cut by a price jump
            else:
                reason = "time"
            exit_px, k = cl[last], last
        buy_px = o[e] * (1 + slip)
        sell_px = exit_px * (1 - slip)
        shares = config.POSITION_EGP / buy_px
        buy_cost = _side_cost(np.float64(config.POSITION_EGP))
        sell_val = shares * sell_px
        pnl = sell_val - _side_cost(sell_val) - config.POSITION_EGP - buy_cost
        out.append({
            "signal_date": h.at[t, "date"], "entry_date": h.at[e, "date"],
            "exit_date": h.at[k, "date"], "exit_idx": k, "signal_idx": t,
            "score": h.at[t, "score"], "rr": h.at[t, "rr"],
            "entry": buy_px, "stop": stop, "target": target, "exit": sell_px,
            "reason": reason, "days": k - e + 1,
            "ret_pct": float(pnl / (config.POSITION_EGP + buy_cost) * 100),
        })
    return pd.DataFrame(out)


def _non_overlapping(cands: np.ndarray, h: pd.DataFrame, last_piece: bool) -> pd.DataFrame:
    """One position per stock at a time: a new signal is taken only after the
    previous trade is closed."""
    rows, free_from = [], -1
    for t in cands:
        if t < free_from:
            continue
        tr = simulate(h, np.array([t]), last_piece)
        if tr.empty:
            continue
        rows.append(tr)
        free_from = int(tr["exit_idx"].iloc[0])
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


# ---------- run over all stocks ----------

BUCKETS = [0, 40, 55, 70, 101]
BUCKET_NAMES = ["<40", "40-54", "55-69", "70+"]


def run(conn, symbols: list[str] | None = None) -> dict:
    symbols = symbols or storage.active_symbols(conn)
    all_days, signal_trades = [], []
    for sym in symbols:
        pieces = segments(conn, sym)
        for i, piece in enumerate(pieces):
            if len(piece) < config.MIN_BARS + 2:
                continue
            h = score_history(piece)
            last_piece = i == len(pieces) - 1
            eligible = (h["score"].notna() & (h["bar_no"] >= config.MIN_BARS)
                        & (h["value_med"] >= config.MIN_DAILY_VALUE_EGP)).to_numpy()
            idx = np.flatnonzero(eligible)
            if idx.size == 0:
                continue
            # Every eligible day as its own trade (overlapping): the baseline
            # and the score buckets.
            tr = simulate(h, idx, last_piece)
            if not tr.empty:
                tr.insert(0, "symbol", sym)
                all_days.append(tr)
            # Real signals (strong/watch), one position per stock at a time.
            sig = idx[(h["score"].to_numpy()[idx] >= config.SCORE_WATCH)
                      & (h["rr"].to_numpy()[idx] >= config.MIN_RR)]
            st = _non_overlapping(sig, h, last_piece)
            if not st.empty:
                st.insert(0, "symbol", sym)
                signal_trades.append(st)

    days = pd.concat(all_days, ignore_index=True) if all_days else pd.DataFrame()
    sigs = pd.concat(signal_trades, ignore_index=True) if signal_trades else pd.DataFrame()
    for df in (days, sigs):
        if not df.empty:
            df["period"] = np.where(pd.to_datetime(df["signal_date"]) >= pd.Timestamp(config.OOS_START),
                                    "out_of_sample", "in_sample")
            df["signal"] = np.where(df["rr"] < config.MIN_RR, "",
                                    np.where(df["score"] >= config.SCORE_STRONG, "strong",
                                             np.where(df["score"] >= config.SCORE_WATCH, "watch", "")))
            df["bucket"] = pd.cut(df["score"], BUCKETS, right=False, labels=BUCKET_NAMES)
    return {"days": days, "signals": sigs}


# ---------- statistics ----------


def stats(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return {"trades": 0}
    r = tr["ret_pct"]
    wins, losses = r[r > 0].sum(), -r[r <= 0].sum()
    return {
        "trades": len(tr), "win_rate": (r > 0).mean() * 100,
        "avg_ret": r.mean(), "median_ret": r.median(),
        "avg_win": r[r > 0].mean(), "avg_loss": r[r <= 0].mean(),
        "profit_factor": wins / losses if losses > 0 else np.nan,
        "hit_target": (tr["reason"] == "target").mean() * 100,
        "hit_stop": (tr["reason"] == "stop").mean() * 100,
        "avg_days": tr["days"].mean(),
    }


def summary_table(res: dict) -> pd.DataFrame:
    """One row per (group, period). Groups:
    baseline_all = every eligible day, any score
    baseline_rr  = every eligible day with R:R >= MIN_RR, any score
    score_<b>    = every eligible day in that score bucket (any R:R)
    rr_score_<b> = same bucket, R:R >= MIN_RR
    watch/strong = the real signals, one position per stock at a time."""
    days, sigs = res["days"], res["signals"]
    rows = []
    for period in ("all", "in_sample", "out_of_sample"):
        d = days if period == "all" or days.empty else days[days["period"] == period]
        s = sigs if period == "all" or sigs.empty else sigs[sigs["period"] == period]
        groups = {"baseline_all": d}
        if not d.empty:
            groups["baseline_rr"] = d[d["rr"] >= config.MIN_RR]
            for b in BUCKET_NAMES:
                groups[f"score_{b}"] = d[d["bucket"] == b]
            for b in BUCKET_NAMES:
                groups[f"rr_score_{b}"] = d[(d["bucket"] == b) & (d["rr"] >= config.MIN_RR)]
        if not s.empty:
            groups["watch"] = s[s["signal"] == "watch"]
            groups["strong"] = s[s["signal"] == "strong"]
            groups["watch+strong"] = s
        for g, tr in groups.items():
            rows.append({"group": g, "period": period, **stats(tr)})
    return pd.DataFrame(rows)


def yearly_table(sigs: pd.DataFrame, days: pd.DataFrame) -> pd.DataFrame:
    """Signals vs baseline per year (is the edge stable or one lucky year?)."""
    if sigs.empty:
        return pd.DataFrame()
    rows = []
    sy = pd.to_datetime(sigs["signal_date"]).dt.year
    dy = pd.to_datetime(days["signal_date"]).dt.year
    for y in sorted(sy.unique()):
        s, b = stats(sigs[sy == y]), stats(days[dy == y])
        rows.append({"year": y, "trades": s["trades"], "win_rate": s.get("win_rate"),
                     "avg_ret": s.get("avg_ret"), "base_win_rate": b.get("win_rate"),
                     "base_avg_ret": b.get("avg_ret")})
    return pd.DataFrame(rows)


def portfolio(sigs: pd.DataFrame, slots: int | None = None) -> dict:
    """Simple account simulation: at most `slots` open trades, each gets
    1/slots of the account at entry. Signals on the same day are taken best
    score first. Shows the drawdown you would actually have lived through."""
    slots = slots or config.PORTFOLIO_SLOTS
    if sigs.empty:
        return {}
    tr = sigs.sort_values(["entry_date", "score"], ascending=[True, False])
    equity, open_pos, curve, taken = 1.0, [], [], 0
    for row in tr.itertuples(index=False):
        # close trades that ended before this entry
        still = []
        for exit_date, stake, ret in open_pos:
            if exit_date < row.entry_date:
                equity += stake * ret / 100
                curve.append((exit_date, equity))
            else:
                still.append((exit_date, stake, ret))
        open_pos = still
        if len(open_pos) >= slots:
            continue
        open_pos.append((row.exit_date, equity / slots, row.ret_pct))
        taken += 1
    for exit_date, stake, ret in sorted(open_pos):
        equity += stake * ret / 100
        curve.append((exit_date, equity))
    c = pd.DataFrame(curve, columns=["date", "equity"]).sort_values("date")
    peak = c["equity"].cummax()
    years = max((pd.Timestamp(c["date"].iloc[-1]) - pd.Timestamp(tr["entry_date"].iloc[0])).days / 365.25, 1e-9)
    return {"trades_taken": taken, "final_multiple": float(equity),
            "cagr_pct": (equity ** (1 / years) - 1) * 100,
            "max_drawdown_pct": float(((c["equity"] / peak) - 1).min() * 100),
            "years": years}


def hist_win_rates() -> dict[str, dict]:
    """Read the saved summary for the daily report: win rate per signal type."""
    path = config.REPORTS_DIR / "backtest_summary.csv"
    if not path.exists():
        return {}
    s = pd.read_csv(path)
    s = s[(s["period"] == "all") & s["group"].isin(["watch", "strong"])]
    return {r.group: {"win_rate": r.win_rate, "avg_ret": r.avg_ret, "trades": r.trades}
            for r in s.itertuples(index=False)}

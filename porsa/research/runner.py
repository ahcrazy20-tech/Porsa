"""Run experiments on the development period, or the frozen finalists on
the holdout. Every run is appended to a log so the number of tries is known."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

from .. import config
from . import engine, experiments, panel, report, strategies

OUT_DIR = config.REPORTS_DIR / "research"
WARMUP_DAYS = 300          # trading days before the holdout start, for indicators only


def load(conn) -> dict:
    p = panel.build(conn, with_score=True)
    egx30 = panel.benchmark_series(conn, "EGX30", p.dates)
    if egx30 is None:
        raise SystemExit("EGX30 is missing: run the `benchmarks` command first.")
    return {"panel": p, "egx30": egx30, "usdegp": panel.benchmark_series(conn, "USDEGP", p.dates)}


def _window(data: dict, stage: str, universe: str | None = None
            ) -> tuple[panel.Panel, pd.Series, pd.Timestamp | None]:
    """stage: dev (before OOS_START), holdout (OOS_START on, with warm-up
    bars before it), full (everything). universe: None = all stocks, "A" or
    "B" = one half of panel.split_symbols."""
    p = data["panel"]
    if universe:
        a, b = panel.split_symbols(p.close.columns)
        p = panel.subset(p, a if universe == "A" else b)
    if stage == "dev":
        p = p.slice(config.OOS_START)
        return p, data["egx30"].reindex(p.dates), None
    if stage == "full":
        return p, data["egx30"].reindex(p.dates), None
    start = pd.Timestamp(config.OOS_START)
    first = max(int(np.searchsorted(p.dates, start)) - WARMUP_DAYS, 0)
    keep = p.dates >= p.dates[first]
    cut = lambda df: df.loc[keep]
    q = panel.Panel(*(cut(getattr(p, f)) for f in panel._FIELDS),
                    extra={k: cut(v) for k, v in p.extra.items()})
    return q, data["egx30"].reindex(q.dates), start


def _usd_cagr(s: pd.Series, usd: pd.Series | None) -> float:
    """CAGR after converting EGP to US dollars (removes the pound's fall)."""
    if usd is None:
        return np.nan
    u = usd.reindex(s.index).ffill().bfill()
    return report._cagr(s / u)


def run_one(data: dict, exp: dict, stage: str) -> tuple[dict, dict]:
    p, egx30, start = _window(data, stage, exp.get("universe"))
    fam = strategies.FAMILIES[exp["family"]]
    params = dict(exp["params"])
    src = params.pop("regime_src", "egx30")
    mkt = egx30 if src == "egx30" else panel.market_index(p, int(src[2:]))   # e.g. "ew50"
    sig = fam(p, mkt, **params)
    stress = exp.get("stress", {})
    if stress.get("min_price"):                   # leave out penny stocks
        sig.entry = sig.entry & (p.close >= stress["min_price"])
    if stress.get("delay"):                       # buy one or more days later
        sig.entry = sig.entry.shift(stress["delay"], fill_value=False)
    if start is not None:                         # holdout: trade only from its first day
        sig.entry = sig.entry.mul(pd.Series(sig.entry.index >= start, index=sig.entry.index),
                                  axis=0).astype(bool)
    rules = engine.Rules(**exp["rules"])
    port = engine.simulate(p, sig, rules, idle_index=egx30)
    allsig = engine.simulate(p, sig, engine.Rules(**{**exp["rules"], "slots": None}), idle_index=egx30)
    eq = port.equity if start is None else port.equity[port.equity.index >= start - pd.Timedelta(days=1)]
    top = exp["params"].get("top", 50)
    ew = panel.market_index(p, top, 63)
    ts, tp = report.trade_stats(allsig.trades), report.trade_stats(port.trades)
    r = allsig.trades["ret_pct"].sort_values(ascending=False) if not allsig.trades.empty else pd.Series(dtype=float)
    top10_share = r.iloc[:10].sum() / r.sum() if r.sum() > 0 else np.nan
    es = report.equity_stats(eq, egx30, port.exposure.reindex(eq.index))
    es_ew = report.equity_stats(eq, ew)
    row = {"stage": stage, "universe": exp.get("universe") or "all", "id": exp["id"],
           "family": exp["family"],
           "params": json.dumps(exp["params"]), "exits": exp["exits"], "slots": rules.slots,
           "rules": rules.label(), "stress": json.dumps(stress) if stress else "",
           "all_trades": ts.get("trades", 0), "all_avg_ret": ts.get("avg_ret"),
           "all_win_rate": ts.get("win_rate"), "all_pf": ts.get("profit_factor"),
           "all_avg_days": ts.get("avg_days"), "all_median": ts.get("median_ret"),
           "all_avg_ex_top10": r.iloc[10:].mean() if len(r) > 10 else np.nan,
           "top10_share_of_profit": top10_share,
           "port_trades": tp.get("trades", 0), "port_avg_ret": tp.get("avg_ret"),
           "cagr": es["cagr"], "max_dd": es["max_dd"], "sharpe": es["sharpe"],
           "sharpe_rf": es["sharpe_rf"], "bench_sharpe_rf": report.equity_stats(
               egx30.reindex(eq.index).ffill().bfill(), egx30)["sharpe_rf"],
           "exposure": es["exposure"],
           "egx30_cagr": es["bench_cagr"], "excess_vs_egx30": es["excess_cagr"],
           "years_beat_egx30": es["years_beat"],
           "ew_cagr": es_ew["bench_cagr"], "excess_vs_ew": es_ew["excess_cagr"],
           "years_beat_ew": es_ew["years_beat"],
           "cagr_usd": _usd_cagr(eq, data.get("usdegp")),
           "egx30_cagr_usd": _usd_cagr(egx30.reindex(eq.index), data.get("usdegp")),
           "run_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}
    detail = {"equity": eq, "trades": port.trades, "all_trades": allsig.trades,
              "yearly": report.yearly_returns(eq, {"EGX30": egx30, f"EW{top}": ew})}
    return row, detail


def _append(path, rows: list[dict]) -> pd.DataFrame:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame(rows)
    if path.exists():
        new = pd.concat([pd.read_csv(path), new], ignore_index=True)
    new.round(3).to_csv(path, index=False)
    return new


def run_dev(data: dict, ids: list[str] | None = None) -> pd.DataFrame:
    exps = [e for e in experiments.EXPERIMENTS if not ids or e["id"] in ids]
    rows = []
    for e in exps:
        row, _ = run_one(data, e, e.get("stage", "dev"))
        rows.append(row)
        print(f"{e['id']:>5} {e['family']:<9} all {row['all_trades']:>5} tr avg {row['all_avg_ret']:+6.2f}% | "
              f"port CAGR {row['cagr']:+6.1f}% DD {row['max_dd']:6.1f}% vs EGX30 {row['excess_vs_egx30']:+6.1f} "
              f"vs EW {row['excess_vs_ew']:+6.1f} beat {row['years_beat_egx30']} "
              f"SharpeRF {row['sharpe_rf']:+.2f}", flush=True)
    res = pd.DataFrame(rows)
    _append(OUT_DIR / "dev_log.csv", rows)
    res.round(3).to_csv(OUT_DIR / "dev_latest.csv", index=False)
    return res


def run_holdout(data: dict) -> pd.DataFrame:
    if not experiments.FINALISTS:
        raise SystemExit("No finalists frozen in experiments.FINALISTS: the holdout stays closed.")
    exps = [e for e in experiments.EXPERIMENTS if e["id"] in experiments.FINALISTS]
    rows, years = [], []
    for e in exps:
        for stage in ("dev", "holdout"):
            row, det = run_one(data, e, stage)
            rows.append(row)
            y = det["yearly"].reset_index()
            y.insert(0, "stage", stage)
            y.insert(0, "id", e["id"])
            years.append(y)
            if stage == "holdout" and not det["trades"].empty:
                det["trades"].round(3).to_csv(OUT_DIR / f"holdout_trades_{e['id']}.csv", index=False)
                det["equity"].round(2).to_csv(OUT_DIR / f"holdout_equity_{e['id']}.csv")
    _append(OUT_DIR / "holdout_log.csv", [r for r in rows if r["stage"] == "holdout"])
    out = pd.DataFrame(rows)
    out.round(3).to_csv(OUT_DIR / "finalists.csv", index=False)
    pd.concat(years).round(2).to_csv(OUT_DIR / "finalists_yearly.csv", index=False)
    return out


def slot_luck(data: dict, runs: int = 40, seed: int = 0) -> pd.DataFrame:
    """How much of a finalist's account result is luck in WHICH signals got a
    slot? Re-run it many times with a random order among same-day signals
    and report the spread of CAGR, with 5 and 10 slots. Diagnostic only:
    nothing here is used to choose settings."""
    rng = np.random.default_rng(seed)
    rows = []
    for e in [e for e in experiments.EXPERIMENTS if e["id"] in experiments.FINALISTS]:
        for stage in ("dev", "holdout"):
            p, egx30, start = _window(data, stage)
            params = dict(e["params"])
            params.pop("regime_src", None)
            sig = strategies.FAMILIES[e["family"]](p, egx30, **params)
            if start is not None:
                sig.entry = sig.entry.mul(pd.Series(sig.entry.index >= start, index=sig.entry.index),
                                          axis=0).astype(bool)
            for slots in (5, 10):
                cagrs = []
                for _ in range(runs):
                    sig.priority = pd.DataFrame(rng.random(sig.entry.shape), index=sig.entry.index,
                                                columns=sig.entry.columns)
                    res = engine.simulate(p, sig, engine.Rules(**{**e["rules"], "slots": slots}))
                    eq = res.equity if start is None else \
                        res.equity[res.equity.index >= start - pd.Timedelta(days=1)]
                    cagrs.append(report._cagr(eq))
                c = np.array(cagrs)
                bench = report._cagr(egx30.reindex(eq.index).ffill().bfill())
                rows.append({"id": e["id"], "stage": stage, "slots": slots, "runs": runs,
                             "cagr_median": np.median(c), "cagr_p10": np.percentile(c, 10),
                             "cagr_p90": np.percentile(c, 90), "egx30_cagr": bench,
                             "share_beating_egx30": float(np.mean(c > bench) * 100)})
                print(f"{e['id']} {stage} slots={slots}: CAGR median {np.median(c):+.1f}% "
                      f"(p10 {np.percentile(c, 10):+.1f}, p90 {np.percentile(c, 90):+.1f}) "
                      f"vs EGX30 {bench:+.1f}% -> beats it in {np.mean(c > bench) * 100:.0f}% of runs",
                      flush=True)
    out = pd.DataFrame(rows)
    out.round(2).to_csv(OUT_DIR / "slot_luck.csv", index=False)
    return out


FINAL_ID = "F5_mmf"   # F5 rules + idle money in a money market fund (round 4 outcome)


def final_experiment() -> dict:
    base = {e["id"]: e for e in experiments.EXPERIMENTS}["F5"]
    return {**base, "id": FINAL_ID, "rules": {**base["rules"], "idle": "mmf"}}


def run_validation(data: dict) -> dict:
    """Round 4 checks of the final strategy on ALL stocks, whole history."""
    from . import validation
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    exp = final_experiment()
    out = {}
    rows = []
    for stage in ("dev", "holdout", "full"):
        row, det = run_one(data, exp, stage)
        rows.append(row)
        out[stage] = det
    pd.DataFrame(rows).round(3).to_csv(OUT_DIR / "final_strategy.csv", index=False)
    out["full"]["yearly"].round(1).to_csv(OUT_DIR / "final_yearly.csv")

    # 1) deflated Sharpe: every variant ever tried in development counts
    log = pd.read_csv(OUT_DIR / "dev_log.csv").drop_duplicates("id", keep="last")
    trials = log["sharpe"].to_numpy()
    eq_dev = out["dev"]["equity"]
    dsr = validation.deflated_sharpe(eq_dev.pct_change().dropna(), trials)
    # 2) bootstrap vs EGX30, development and whole history
    boot = {s: validation.block_bootstrap(out[s]["equity"], data["egx30"]) for s in ("dev", "full")}
    # 3) walk-forward over the fixed candidate grid, all stocks
    p, egx30, _ = _window(data, "full")
    wf = validation.walk_forward(p, egx30, idle="mmf")
    wf["picks"].round(2).to_csv(OUT_DIR / "walk_forward_picks.csv", index=False)
    wf_eq = wf["equity"]
    wf_years = report.yearly_returns(wf_eq, {"EGX30": egx30, "F5_mmf": out["full"]["equity"]})
    wf_years.round(1).to_csv(OUT_DIR / "walk_forward_yearly.csv")
    summary = {
        "deflated_sharpe": dsr, "bootstrap_dev": boot["dev"], "bootstrap_full": boot["full"],
        "walk_forward": {"cagr": report._cagr(wf_eq), "max_dd": report._max_dd(wf_eq),
                         "egx30_cagr": report._cagr(egx30.reindex(wf_eq.index).ffill()),
                         "f5_mmf_cagr_same_years": report._cagr(
                             out["full"]["equity"].reindex(wf_eq.index).ffill())},
    }
    flat = [{"check": k, "metric": m, "value": v} for k, d in summary.items() for m, v in d.items()]
    pd.DataFrame(flat).to_csv(OUT_DIR / "validation_summary.csv", index=False)
    return {"rows": rows, "summary": summary, "wf_picks": wf["picks"], "wf_years": wf_years}

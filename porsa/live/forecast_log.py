"""Live record of the program's forecasts, scored against real closes.

Every trading day (daily job):
1. The ~80% range (rangecast, rolling-calibrated) of every liquid stock is saved as "pending".
   After 5 / 10 / 20 trading days the real close is compared with the range:
   inside, below or above. Totals per horizon and per day go to the log.
2. The 10 stocks with the highest phase 2 score (not excluded) are saved as
   the "top 10 watchlist". The score had NO edge in the backtest, so this list
   is UNTESTED; it is recorded to see, live, whether it beats the average stock.
   Each row also keeps the previous close (pc), the day's move (chg), the range
   model's middle move (mid, a lean only) and, a day later, the next day's move (r1).

Files:
    data/paper/forecast_pending.json  ranges waiting for their outcome (state)
    docs/data/forecast_log.json       what the app shows (totals, days, top 10 history)
    docs/data/flog/SYM.json           day by day record for one stock (range, then the real close)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .. import config

HORIZONS = (5, 10, 20)
PENDING = config.ROOT_DIR / "data" / "paper" / "forecast_pending.json"
LOG = config.ROOT_DIR / "docs" / "data" / "forecast_log.json"
TOP_N = 10
KEEP_TOP_DAYS = 250          # top 10 history kept in the app file (about a year)
STOCK_DIR = config.ROOT_DIR / "docs" / "data" / "flog"
KEEP_STOCK_DAYS = 250        # per-stock history kept (about a year)


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _empty_log() -> dict:
    return {"schema_version": 1, "last_logged": None,
            "totals": {str(h): {"n": 0, "inside": 0, "below": 0, "above": 0} for h in HORIZONS},
            "days": {}, "top10": []}


def _r(x, nd=2):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def update(p, rng: dict, scores, pending_path: Path = PENDING, log_path: Path = LOG,
           stock_dir: Path | None = STOCK_DIR) -> dict:
    """Score matured forecasts, then add today's. Returns the log."""
    log = _load(log_path, None) or _empty_log()
    pending = _load(pending_path, [])
    pos = {str(d.date()): i for i, d in enumerate(p.dates)}
    n_dates = len(p.dates)
    cf = p.close_ff

    def actual(sym, date, h):
        i = pos.get(date)
        if i is None or i + h >= n_dates or sym not in cf.columns:
            return None
        v = cf[sym].iat[i + h]
        return float(v) if np.isfinite(v) else None

    # 1. ranges that reached their horizon
    touched: dict[str, list] = {}      # sym -> [(date, horizon, real close, inside/below/above)]
    added: dict[str, dict] = {}        # sym -> today's new entry
    keep = []
    for row in pending:
        for h in HORIZONS:
            k = str(h)
            if k in row["done"] or k not in row["h"]:
                continue
            a = actual(row["sym"], row["date"], h)
            if a is None:
                continue
            lo, hi = row["h"][k]
            where = "below" if a < lo else "above" if a > hi else "inside"
            t = log["totals"][k]
            t["n"] += 1
            t[where] += 1
            day = log["days"].setdefault(row["date"], {})
            dh = day.setdefault(k, {"n": 0, "inside": 0, "sum_ret": 0.0, "up": 0})
            ret = (a / row["c"] - 1) * 100
            dh["n"] += 1
            dh["inside"] += where == "inside"
            dh["sum_ret"] = round(dh["sum_ret"] + ret, 4)
            dh["up"] += ret > 0
            row["done"].append(k)
            touched.setdefault(row["sym"], []).append((row["date"], k, a, where))
        if len(row["done"]) < len([k for k in row["h"]]):
            keep.append(row)
    pending = keep

    # top 10 outcomes (+ the next day's move, and the day's own move for old rows)
    for e in log["top10"]:
        i = pos.get(e["date"])
        if "pc" not in e and i is not None and i >= 1 and e["sym"] in cf.columns:
            pc = cf[e["sym"]].iat[i - 1]
            if np.isfinite(pc) and pc > 0:
                e["pc"] = _r(float(pc), 3)
                e["chg"] = _r((e["c"] / float(pc) - 1) * 100)
        if e.get("r1") is None:
            a = actual(e["sym"], e["date"], 1)
            if a is not None:
                e["r1"] = _r((a / e["c"] - 1) * 100)
        for h in HORIZONS:
            k = str(h)
            if e.get(f"r{k}") is not None:
                continue
            a = actual(e["sym"], e["date"], h)
            if a is None:
                continue
            e[f"r{k}"] = _r((a / e["c"] - 1) * 100)
            rg = e.get("rng", {}).get(k)
            if rg:
                e[f"in{k}"] = rg[0] <= a <= rg[1]

    # 2. today's forecasts (once per data date)
    today = str(p.dates[-1].date())
    if log["last_logged"] != today:
        for sym, r in rng.items():
            if r.get("date") != today:
                continue
            c = float(p.close[sym].iat[-1])
            hh = {k: [v["lo"], v["hi"]] for k, v in r["h"].items()}
            pending.append({"date": today, "sym": sym, "c": c, "done": [], "h": hh})
            added[sym] = {"d": today, "c": _r(c, 3), "rng": hh}
        if scores is not None and len(scores):
            ok = scores[(scores["excluded"].fillna("") == "") & scores["score"].notna()]
            ok = ok[ok["symbol"].isin(list(rng))].sort_values("score", ascending=False).head(TOP_N)
            for rank, row in enumerate(ok.itertuples(), 1):
                r = rng[row.symbol]
                c = float(p.close[row.symbol].iat[-1])
                e = {"date": today, "rank": rank, "sym": row.symbol,
                     "score": _r(row.score, 0), "signal": row.signal or "", "c": _r(c, 3),
                     "rng": {k: [v["lo"], v["hi"]] for k, v in r["h"].items()},
                     # the range model's middle (50%) move per horizon. Its up/down call was
                     # ~50% right out of sample (rangecast docstring): a lean, not a prediction.
                     "mid": {k: v.get("mid_pct") for k, v in r["h"].items()}}
                pc = float(cf[row.symbol].iat[-2]) if n_dates >= 2 else float("nan")
                if np.isfinite(pc) and pc > 0:
                    e["pc"], e["chg"] = _r(pc, 3), _r((c / pc - 1) * 100)
                log["top10"].append(e)
        log["last_logged"] = today
    days_kept = sorted({e["date"] for e in log["top10"]})[-KEEP_TOP_DAYS:]
    log["top10"] = [e for e in log["top10"] if e["date"] in set(days_kept)]
    log["data_date"] = today

    if stock_dir is not None:
        _write_stocks(stock_dir, touched, added)

    pending_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pending_path.write_text(json.dumps(pending, separators=(",", ":")), encoding="utf-8")
    log_path.write_text(json.dumps(log, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                        encoding="utf-8")
    return log


def _write_stocks(stock_dir: Path, touched: dict, added: dict) -> None:
    """Per-stock day by day file: each entry = one day's range, then the real close
    (a{H}) and where it landed (w{H}: inside / below / above) once H days passed."""
    stock_dir.mkdir(parents=True, exist_ok=True)
    for sym in set(touched) | set(added):
        path = stock_dir / f"{sym}.json"
        doc = _load(path, None) or {"symbol": sym, "days": []}
        by_date = {e["d"]: e for e in doc["days"]}
        for date, k, a, where in touched.get(sym, []):
            e = by_date.get(date)
            if e is not None:
                e[f"a{k}"] = _r(a, 3)
                e[f"w{k}"] = where
        if sym in added and added[sym]["d"] not in by_date:
            doc["days"].append(added[sym])
        doc["days"] = sorted(doc["days"], key=lambda e: e["d"])[-KEEP_STOCK_DAYS:]
        path.write_text(json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                        encoding="utf-8")

"""Command line entry point.

    python -m porsa.cli symbols              # refresh the list of EGX stocks
    python -m porsa.cli backfill             # download full history for all stocks
    python -m porsa.cli update               # daily update (run after market close)
    python -m porsa.cli check                # data quality report
    python -m porsa.cli status               # what is in the database
    python -m porsa.cli analyze              # indicators + score for all stocks
    python -m porsa.cli backtest             # test the score on past data (phase 3)
    python -m porsa.cli benchmarks           # download EGX30 / USDEGP history (phase 3b)
    python -m porsa.cli research --stage dev       # phase 3b experiments on 2015-2021
    python -m porsa.cli research --stage holdout   # frozen finalists on 2022+ (run rarely!)
    python -m porsa.cli research --stage validate  # round 4 checks of the final strategy
    python -m porsa.cli daily                # phase 4: signals + paper portfolio + JSON + Telegram
    python -m porsa.cli telegram-test        # send a test message / show your chat id

Add --symbols COMI ETEL to work on a few stocks only (good for testing).
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import backtest, config, pipeline, quality, scoring, storage
from .providers import ProviderError, get_provider


def _print_summary(summary: dict) -> None:
    print("\n=== Summary ===")
    print(f"updated: {summary['ok']}   full reloads: {summary['full_reload']}   "
          f"errors: {summary['error']}")
    if summary["errors"]:
        print("failed symbols:", " ".join(summary["errors"]))


def _print_issues(issues) -> None:
    print("\n=== Data quality ===")
    if issues.empty:
        print("No issues found.")
        return
    print(issues.groupby("issue").size().to_string())

    # The important list: lasting jumps in stocks that are actually tradable.
    illiquid = set(issues.loc[issues["issue"] == "illiquid", "symbol"])
    jumps = issues[(issues["issue"] == "price_jump") & ~issues["symbol"].isin(illiquid)]
    print(f"\nPrice jumps in liquid stocks (possible unadjusted bonus shares/split): {len(jumps)}")
    if not jumps.empty:
        print(jumps.sort_values("date", ascending=False).head(50)
              .to_string(index=False, max_colwidth=80))
    other = issues[issues["issue"].isin(["no_data", "stale"])]
    if not other.empty:
        print("\nNo data / stale:")
        print(other.to_string(index=False, max_colwidth=80))
    print("\nIlliquid stocks:", len(illiquid), "(full list in table data_issues)")


REPORT_COLS = ["symbol", "name", "signal", "score", "close", "target", "stop",
               "target_pct", "stop_pct", "rr", "trend", "momentum", "macd", "volume",
               "setup", "rsi", "atr_pct", "vol_ratio", "support", "resistance",
               "target_basis", "value_m_egp", "bars", "date", "excluded",
               "hist_win_rate", "hist_avg_ret", "hist_trades"]


def _analyze(conn, symbols, top: int) -> None:
    result = scoring.analyze_all(conn, symbols)
    if "score" not in result:
        print("No stock has enough data to score.")
        return
    # Historical result of the same signal type, from the last backtest.
    hist = backtest.hist_win_rates()
    for col, key in [("hist_win_rate", "win_rate"), ("hist_avg_ret", "avg_ret"),
                     ("hist_trades", "trades")]:
        result[col] = [hist.get(sig, {}).get(key) if sig else None
                       for sig in result.get("signal", [""] * len(result))]
    result = result.reindex(columns=REPORT_COLS).round(2)
    config.REPORTS_DIR.mkdir(exist_ok=True)
    path = config.REPORTS_DIR / "latest_scores.csv"
    result.to_csv(path, index=False)

    pickable = result[result["excluded"] == ""]
    show = ["symbol", "score", "close", "target", "stop", "target_pct", "stop_pct", "rr", "rsi"]
    print(f"=== Analysis for {pickable['date'].max()} ===")
    print(f"scored: {result['score'].notna().sum()}   pickable: {len(pickable)}   "
          f"excluded: {len(result) - len(pickable)}")
    print(result.loc[result["excluded"] != "", "excluded"].value_counts().to_string())

    picks = pickable[pickable["signal"] != ""]
    print(f"\n=== Picks (score >= {config.SCORE_WATCH} and R:R >= {config.MIN_RR}): {len(picks)} ===")
    print(picks[["signal"] + show + ["hist_win_rate", "hist_avg_ret"]].to_string(index=False)
          if not picks.empty else "None today.")

    waiting = pickable[(pickable["signal"] == "") & (pickable["score"] >= config.SCORE_WATCH)]
    print(f"\n=== Good chart but weak R:R (wait for a pullback or a breakout): {len(waiting)} ===")
    if not waiting.empty:
        print(waiting[show].head(top).to_string(index=False))

    print(f"\n=== Top {top} pickable by score ===")
    print(pickable[show].head(top).to_string(index=False))
    print(f"\nFull table: {path.relative_to(config.ROOT_DIR)}")
    if not hist:
        print("No backtest results yet: run `backtest` to fill hist_win_rate.")
    else:
        for sig, h in hist.items():
            print(f"Backtest {sig}: win rate {h['win_rate']:.1f}%, average trade "
                  f"{h['avg_ret']:+.2f}% after costs ({h['trades']:.0f} past trades)")
        if all(h["avg_ret"] <= 0 for h in hist.values()):
            print("WARNING: in the backtest these signals LOST money on average after costs. "
                  "Treat them as a watchlist, not buy orders.")


def _backtest(conn, symbols) -> None:
    res = backtest.run(conn, symbols)
    if res["days"].empty:
        print("Not enough data to backtest.")
        return
    summary = backtest.summary_table(res)
    yearly = backtest.yearly_table(res["signals"], res["days"])
    port = backtest.portfolio(res["signals"])
    config.REPORTS_DIR.mkdir(exist_ok=True)
    out = config.REPORTS_DIR
    summary.round(2).to_csv(out / "backtest_summary.csv", index=False)
    yearly.round(2).to_csv(out / "backtest_yearly.csv", index=False)
    if not res["signals"].empty:
        cols = ["symbol", "signal", "period", "signal_date", "entry_date", "exit_date",
                "score", "rr", "entry", "stop", "target", "exit", "reason", "days", "ret_pct"]
        res["signals"][cols].round(3).to_csv(out / "backtest_trades.csv", index=False)

    main_groups = ["baseline_all", "baseline_rr", "rr_score_<40", "rr_score_40-54",
                   "rr_score_55-69", "rr_score_70+", "watch", "strong", "watch+strong"]
    show = ["group", "trades", "win_rate", "avg_ret", "median_ret", "profit_factor",
            "hit_target", "hit_stop", "avg_days"]
    print("=== Backtest of the phase 2 score ===")
    print(f"costs per side: {config.COST_PCT_PER_SIDE * 100:.3f}% + {config.COST_FIXED_EGP:g} EGP "
          f"+ FRA; slippage {config.SLIPPAGE_LIQUID * 100:.1f}% / {config.SLIPPAGE_THIN * 100:.1f}% "
          f"per side; max hold {config.MAX_HOLD_DAYS} days; returns are % per trade after all costs")
    for period in ("all", "in_sample", "out_of_sample"):
        t = summary[(summary["period"] == period) & summary["group"].isin(main_groups)]
        print(f"\n--- {period} ---")
        print(t[show].round(2).to_string(index=False))
    print("\n--- signals vs baseline by year ---")
    print(yearly.round(2).to_string(index=False))
    if port:
        print(f"\n--- account with {config.PORTFOLIO_SLOTS} slots ---")
        print(f"trades taken {port['trades_taken']}, money x{port['final_multiple']:.2f} in "
              f"{port['years']:.1f} years (CAGR {port['cagr_pct']:+.1f}%), "
              f"worst drawdown {port['max_drawdown_pct']:.1f}%")
    sig = summary[(summary["period"] == "all") & (summary["group"] == "watch+strong")]
    base = summary[(summary["period"] == "all") & (summary["group"] == "baseline_rr")]
    if not sig.empty and not base.empty:
        s_ret, b_ret = sig["avg_ret"].iloc[0], base["avg_ret"].iloc[0]
        print("\n=== Verdict ===")
        if s_ret <= 0:
            print(f"NO tradable edge: signals average {s_ret:+.2f}% per trade after costs.")
        else:
            print(f"Signals average {s_ret:+.2f}% per trade after costs.")
        print(f"Same rules on any stock with R:R >= {config.MIN_RR}: {b_ret:+.2f}%. "
              f"Score adds {s_ret - b_ret:+.2f} points per trade.")
    print(f"\nFiles: reports/backtest_summary.csv, backtest_yearly.csv, backtest_trades.csv")
    print("Note: only stocks listed today are tested (delisted ones missing) -> results are flattered.")


def _research(conn, stage: str) -> None:
    import warnings

    import pandas as pd

    from .research import experiments, runner
    warnings.filterwarnings("ignore")
    pd.set_option("display.width", 250)
    data = runner.load(conn)
    if stage == "dev":
        print(f"=== Phase 3b: {len(experiments.EXPERIMENTS)} experiments on data before "
              f"{config.OOS_START} ===")
        runner.run_dev(data)
        print("\nFull table: reports/research/dev_latest.csv (every run is logged in dev_log.csv)")
        return
    if stage == "validate":
        r = runner.run_validation(data)
        cols = ["stage", "all_trades", "all_avg_ret", "cagr", "max_dd", "sharpe_rf", "egx30_cagr",
                "excess_vs_egx30", "years_beat_egx30", "cagr_usd", "egx30_cagr_usd", "exposure"]
        print(f"=== Final strategy {runner.FINAL_ID}: F5 rules + idle money in a money market fund ===")
        print(pd.DataFrame(r["rows"])[cols].round(2).to_string(index=False))
        for k, v in r["summary"].items():
            print(f"\n--- {k} ---")
            for m, val in v.items():
                print(f"{m}: {val:.3f}")
        print("\n--- walk-forward: each year picks the best of the grid over the previous 3 years ---")
        print(r["wf_picks"].round(2).to_string(index=False))
        print(r["wf_years"].round(1).to_string())
        print("\nFiles: reports/research/final_*.csv, validation_summary.csv, walk_forward_*.csv")
        return
    print(f"=== Phase 3b HOLDOUT ({config.OOS_START} ->): finalists {experiments.FINALISTS} ===")
    print(f"Variants tried on the development period before choosing: {len(experiments.EXPERIMENTS)}")
    out = runner.run_holdout(data)
    cols = ["id", "stage", "all_trades", "all_avg_ret", "all_avg_ex_top10", "all_win_rate", "cagr",
            "max_dd", "egx30_cagr", "ew_cagr", "excess_vs_egx30", "years_beat_egx30",
            "cagr_usd", "egx30_cagr_usd", "exposure"]
    print(out[cols].round(2).to_string(index=False))
    y = pd.read_csv(runner.OUT_DIR / "finalists_yearly.csv")
    print("\n--- holdout years (% return) ---")
    print(y[y["stage"] == "holdout"].round(1).to_string(index=False))
    print("\n--- luck: same rules, random choice among same-day signals ---")
    runner.slot_luck(data)
    print("\nFiles: reports/research/finalists.csv, finalists_yearly.csv, slot_luck.csv, "
          "holdout_log.csv (one row per holdout run: keep it short!)")


def _daily(conn, send: bool) -> None:
    import warnings

    from .live import daily, telegram
    warnings.filterwarnings("ignore")
    out = daily.run(conn)
    msg = telegram.format_report(out)
    print(msg)
    print(f"\nFiles: {config.PAPER_STATE}, "
          f"{config.LATEST_JSON}")
    if send:
        telegram.send(msg)


def _telegram_test() -> int:
    from .live import telegram
    if not config.TELEGRAM_BOT_TOKEN:
        print("TELEGRAM_BOT_TOKEN is not set. Add it in GitHub: Settings -> Secrets and variables -> "
              "Actions -> New repository secret.")
        return 1
    chats = telegram.find_chat_ids()
    if chats:
        print("Chats that wrote to the bot (put the number in the TELEGRAM_CHAT_ID secret):")
        for cid, name in chats:
            print(f"  chat id: {cid}   ({name})")
    elif not config.TELEGRAM_CHAT_ID:
        print("No chat found. Open your bot in Telegram, press Start (or send /start), then run this again.")
    if config.TELEGRAM_CHAT_ID:
        ok = telegram.send("✅ Porsa: البوت شغال. التقرير اليومي هيوصلك هنا بعد إقفال البورصة.")
        return 0 if ok else 1
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except ProviderError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 2


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="porsa", description="EGX data downloader")
    parser.add_argument("command", choices=["symbols", "backfill", "update", "check", "status", "analyze", "backtest",
                                            "benchmarks", "research", "daily", "appdata", "compare", "telegram-test"])
    parser.add_argument("--stage", choices=["dev", "holdout", "validate"], default="dev",
                        help="research: development period or holdout")
    parser.add_argument("--top", type=int, default=20, help="rows to show in analyze")
    parser.add_argument("--symbols", nargs="+", help="only these tickers, e.g. COMI ETEL")
    parser.add_argument("--out", help="appdata: output folder (default app-data/)")
    parser.add_argument("--no-send", action="store_true", help="daily: do not send to Telegram")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    conn = storage.connect()
    symbols = [s.upper() for s in args.symbols] if args.symbols else None

    if args.command == "status":
        n_sym = conn.execute("SELECT COUNT(*) FROM symbols WHERE active = 1").fetchone()[0]
        n_rows, first, last = conn.execute(
            "SELECT COUNT(*), MIN(date), MAX(date) FROM prices").fetchone()
        errors = conn.execute("SELECT COUNT(*) FROM fetch_log WHERE status = 'error'").fetchone()[0]
        issues = conn.execute("SELECT COUNT(*) FROM data_issues").fetchone()[0]
        size_mb = config.DB_PATH.stat().st_size / 1e6
        print(f"database: {config.DB_PATH} ({size_mb:.1f} MB)")
        print(f"active symbols: {n_sym}\nprice rows: {n_rows} ({first} -> {last})")
        print(f"symbols with fetch errors: {errors}\nopen data issues: {issues}")
        return 0

    if args.command == "analyze":
        _analyze(conn, symbols, args.top)
        return 0

    if args.command == "backtest":
        _backtest(conn, symbols)
        return 0

    if args.command == "telegram-test":
        return _telegram_test()

    if args.command == "daily":
        _daily(conn, send=not args.no_send)
        return 0

    if args.command == "appdata":
        import warnings

        from .live import appdata
        warnings.filterwarnings("ignore")
        print(appdata.build(conn, args.out or config.APP_DATA_DIR))
        return 0

    if args.command == "compare":   # several strategies, honest fills (research/compare.py)
        from .research import compare
        compare.run(conn)
        return 0

    if args.command == "research":
        _research(conn, args.stage)
        return 0

    if args.command == "check":
        _print_issues(quality.run_checks(conn, pipeline.cairo_now().date(), symbols))
        return 0

    provider = get_provider()

    if args.command == "benchmarks":
        print("=== Benchmarks ===")
        for name, msg in pipeline.fetch_benchmarks(conn, provider).items():
            print(f"{name}: {msg}")
        return 0

    if args.command == "symbols" or (not symbols and not storage.active_symbols(conn)):
        result = pipeline.refresh_symbols(conn, provider)
        print(f"{len(result)} symbols saved to {config.SYMBOLS_CSV}")
        if args.command == "symbols":
            return 0

    if args.command == "update" and not symbols:
        pipeline.refresh_symbols(conn, provider)  # catch new listings / delistings

    summary = pipeline.run(conn, provider, symbols, force_full=(args.command == "backfill"))
    _print_summary(summary)
    _print_issues(quality.run_checks(conn, pipeline.cairo_now().date(), symbols))
    return 1 if summary["error"] and not (summary["ok"] or summary["full_reload"]) else 0


if __name__ == "__main__":
    sys.exit(main())

"""Command line entry point.

    python -m porsa.cli symbols              # refresh the list of EGX stocks
    python -m porsa.cli backfill             # download full history for all stocks
    python -m porsa.cli update               # daily update (run after market close)
    python -m porsa.cli check                # data quality report
    python -m porsa.cli status               # what is in the database
    python -m porsa.cli analyze              # indicators + score for all stocks

Add --symbols COMI ETEL to work on a few stocks only (good for testing).
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import config, pipeline, quality, scoring, storage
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
               "target_basis", "value_m_egp", "bars", "date", "excluded"]


def _analyze(conn, symbols, top: int) -> None:
    result = scoring.analyze_all(conn, symbols)
    if "score" not in result:
        print("No stock has enough data to score.")
        return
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
    print(picks[["signal"] + show].to_string(index=False) if not picks.empty else "None today.")

    waiting = pickable[(pickable["signal"] == "") & (pickable["score"] >= config.SCORE_WATCH)]
    print(f"\n=== Good chart but weak R:R (wait for a pullback or a breakout): {len(waiting)} ===")
    if not waiting.empty:
        print(waiting[show].head(top).to_string(index=False))

    print(f"\n=== Top {top} pickable by score ===")
    print(pickable[show].head(top).to_string(index=False))
    print(f"\nFull table: {path.relative_to(config.ROOT_DIR)}")
    print("Scores are NOT backtested yet (phase 3). Treat them as a watchlist, not buy orders.")


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except ProviderError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 2


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="porsa", description="EGX data downloader")
    parser.add_argument("command", choices=["symbols", "backfill", "update", "check", "status", "analyze"])
    parser.add_argument("--top", type=int, default=20, help="rows to show in analyze")
    parser.add_argument("--symbols", nargs="+", help="only these tickers, e.g. COMI ETEL")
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

    if args.command == "check":
        _print_issues(quality.run_checks(conn, pipeline.cairo_now().date(), symbols))
        return 0

    provider = get_provider()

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

"""Central settings. Change values here instead of inside the code."""
import os
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_PATH = Path(os.environ.get("PORSA_DB", DATA_DIR / "porsa.db"))
SYMBOLS_CSV = DATA_DIR / "symbols.csv"

# Which data provider to use. Later: "eodhd".
PROVIDER = os.environ.get("PORSA_PROVIDER", "tradingview")

# Exchange code as the provider knows it.
EXCHANGE = "EGX"

# Keep history from this date only (keeps the SQLite file small enough for git).
HISTORY_START = date(2015, 1, 1)

# Max daily bars to ask for on a full download (~ 10+ years of trading days).
FULL_HISTORY_BARS = 3500

# On a daily update, fetch this many recent bars and compare them with what we
# already stored. If they differ, the provider re-adjusted history (bonus shares
# / split), so we re-download the whole history of that symbol.
UPDATE_BARS = 30
ADJUSTMENT_TOLERANCE = 0.005  # 0.5% price difference = history was re-adjusted

# Polite delay between requests (seconds) and retry settings.
REQUEST_DELAY = 1.0
MAX_RETRIES = 3

# EGX trading session ends 14:30 Cairo time. A bar for "today" fetched before
# this hour is incomplete and is dropped.
MARKET_CLOSE_HOUR_CAIRO = 15

# --- Data quality thresholds ---
# EGX daily price limit is about +/-20%, but it is measured from the exchange's
# reference price, not from the last trade, so real close-to-close moves of
# 21-29% happen (seen in the 2015-2026 data). Above 30% is not a normal trading
# day: usually an unadjusted corporate action (bonus shares, split) or bad data.
# Note: a small bonus (e.g. 1 free share per 4 = -20%) hides inside normal
# moves and cannot be caught by this check.
MAX_DAILY_MOVE = 0.30
# Symbol with no new bar for this many calendar days is flagged as stale.
STALE_DAYS = 10
# Fewer bars than this = too little history to analyse.
MIN_BARS = 120
# A big move that comes back within this many days is a spike (bad tick or
# a very thin trade), not a real price level change.
SPIKE_REVERT_DAYS = 3
SPIKE_REVERT_TOLERANCE = 0.10
# Median daily traded value (EGP) over the last LIQUIDITY_BARS bars below this
# = illiquid: hard to enter/exit at the shown prices, data is also noisier.
MIN_DAILY_VALUE_EGP = 1_000_000
LIQUIDITY_BARS = 60

# --- Phase 2: indicators ---
MA_PERIODS = (20, 50, 200)
RSI_PERIOD = 14
MACD_PARAMS = (12, 26, 9)   # fast, slow, signal
ATR_PERIOD = 14
VOLUME_AVG_BARS = 20
# Support/resistance = swing highs/lows in the last SR_LOOKBACK bars. A swing
# point is the highest/lowest bar among SR_SWING_BARS bars on each side.
SR_LOOKBACK = 120
SR_SWING_BARS = 5
# Ignore levels closer than this many ATRs to the close (too close = noise).
SR_MIN_GAP_ATR = 0.5

# --- Phase 2: score, target, stop ---
# Stop = SL_ATR_BUFFER x ATR below the nearest support, but never closer than
# SL_MIN_ATR x ATR and never farther than SL_MAX_ATR x ATR from the close.
SL_ATR_BUFFER = 0.5
SL_MIN_ATR = 1.0
SL_MAX_ATR = 3.0
# Target = nearest resistance above. No resistance (price at a new high) ->
# close + TARGET_ATR x ATR. Capped at TARGET_MAX_ATR x ATR: a far-away
# resistance is not a realistic target for a trade of days to weeks.
TARGET_ATR = 3.0
TARGET_MAX_ATR = 4.0
# Labels shown in the report. These cut-offs are NOT proven yet: phase 3
# (backtest) must tell us if high scores really win more often.
SCORE_STRONG = 70
SCORE_WATCH = 55
# A stock gets a strong/watch label only if reward/risk is at least this.
# A great chart with the target 1% away is not a trade.
MIN_RR = 1.5

# --- Phase 2: which stocks can be picked ---
# Illiquid stocks (median daily value < MIN_DAILY_VALUE_EGP) are scored but
# left out of the picks. Set to False to include them.
EXCLUDE_ILLIQUID = True
# Stocks whose last bar is this many calendar days older than the newest bar
# in the database are left out (suspended / delisted).
MAX_LAG_DAYS = 5
REPORTS_DIR = ROOT_DIR / "reports"

# --- Phase 3: backtest ---
# Trading costs per order (buy or sell), from Thndr's fee page (checked
# 2026-12): brokerage 0.1% + 2 EGP fixed, EGX 0.01%, MCDR 0.01%,
# FRA 0.005% (min 1 EGP), risk insurance 0.005%, stamp duty 0.05%.
COST_PCT_PER_SIDE = 0.001 + 0.0001 + 0.0001 + 0.00005 + 0.0005   # FRA handled below
COST_FIXED_EGP = 2.0
FRA_PCT = 0.00005
FRA_MIN_EGP = 1.0
# Money put in each trade. Matters only because of the fixed fees.
POSITION_EGP = 20_000
# Slippage per side (buy a bit higher, sell a bit lower than the bar price).
# Thinner stocks have wider spreads. Liquidity is measured on the signal day.
SLIPPAGE_LIQUID = 0.003        # median daily value >= SLIPPAGE_LIQUID_EGP
SLIPPAGE_THIN = 0.006          # MIN_DAILY_VALUE_EGP .. SLIPPAGE_LIQUID_EGP
SLIPPAGE_LIQUID_EGP = 5_000_000
# Close the trade at the close after this many trading days if neither the
# target nor the stop was hit.
MAX_HOLD_DAYS = 20
# Out-of-sample split: results from this date on were never used to choose
# anything. Any future tuning of weights must use only data before it.
OOS_START = date(2022, 1, 1)
# Portfolio simulation: at most this many open trades, equal money each.
PORTFOLIO_SLOTS = 5

# --- Benchmarks (phase 3b) ---
# name in our DB -> (ticker, exchange) on the data provider. EGX30 is the main
# index; USDEGP shows how much of a nominal EGP gain is just the pound falling.
BENCHMARKS = {
    "EGX30": ("EGX30", "EGX"),
    "EGX70EWI": ("EGX70EWI", "EGX"),
    "EGX100EWI": ("EGX100EWI", "EGX"),
    "USDEGP": ("USDEGP", "FX_IDC"),
    # Gold spot in USD per troy ounce, for the app's gold page (not used by
    # any strategy).
    "XAUUSD": ("XAUUSD", "OANDA"),
}

# --- Phase 3b: what idle cash earns ---
# Central Bank of Egypt overnight DEPOSIT rate, from each change date
# (approximate history from CBE MPC decisions, typed by hand: check before
# relying on it; the last value is assumed to hold until it is updated).
# Egyptian money market funds pay roughly this rate minus fees/tax, so the
# simulation credits CBE rate - CASH_SPREAD on uninvested cash.
CBE_DEPOSIT_RATE = [
    ("2015-01-01", 9.25), ("2015-01-15", 8.75), ("2015-12-17", 9.25),
    ("2016-03-17", 10.75), ("2016-06-16", 11.75), ("2016-11-03", 14.75),
    ("2017-05-21", 16.75), ("2017-07-06", 18.75),
    ("2018-02-15", 17.75), ("2018-03-29", 16.75),
    ("2019-02-14", 15.75), ("2019-08-22", 14.25), ("2019-09-26", 13.25), ("2019-11-14", 12.25),
    ("2020-03-16", 9.25), ("2020-09-24", 8.75), ("2020-11-12", 8.25),
    ("2022-03-21", 9.25), ("2022-05-19", 11.25), ("2022-10-27", 13.25), ("2022-12-22", 16.25),
    ("2023-03-30", 18.25), ("2023-08-03", 19.25),
    ("2024-02-01", 21.25), ("2024-03-06", 27.25),
    ("2025-04-17", 25.00), ("2025-05-22", 24.00), ("2025-08-28", 22.00), ("2025-10-02", 21.00),
    # added 2026-12-10 from news reports: cuts in Dec 2025 and Feb 2026, then a
    # +1 point hike on 2026-10-29 (first hike since 2024)
    ("2025-12-25", 20.00), ("2026-02-12", 19.00), ("2026-10-29", 20.00),
]
CASH_SPREAD = 3.0      # percentage points below the CBE rate (fund fees, tax, delays)

# --- Phase 4: daily signals, paper trading, Telegram ---
# Paper portfolio (forward test of the final strategy). Created on the first
# `daily` run with PAPER_START_EQUITY; delete the file to start over.
PAPER_STATE = Path(os.environ.get("PORSA_PAPER", DATA_DIR / "paper" / "portfolio.json"))
PAPER_START_EQUITY = 100_000.0
# Second paper portfolio (G6, honest next-close fills), started 2026-12-11 at
# AHMED's request so F5 and G6 run side by side. Same rules for deleting.
PAPER_STATE_G6 = Path(os.environ.get("PORSA_PAPER_G6", DATA_DIR / "paper" / "portfolio_g6.json"))
# JSON read by the phone dashboard (served from the repo, see PROJECT_STATUS.md).
LATEST_JSON = Path(os.environ.get("PORSA_LATEST_JSON", ROOT_DIR / "docs" / "data" / "latest.json"))
# Files for the app's "any stock" and gold pages (pushed to the app-data branch).
APP_DATA_DIR = Path(os.environ.get("PORSA_APP_DATA", ROOT_DIR / "app-data"))
# Telegram bot (set as GitHub secrets, never in the code).
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Optional TradingView login (read from environment, never hard-code it).
TV_USERNAME = os.environ.get("TV_USERNAME")
TV_PASSWORD = os.environ.get("TV_PASSWORD")

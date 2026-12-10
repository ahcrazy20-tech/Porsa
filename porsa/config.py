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

# Optional TradingView login (read from environment, never hard-code it).
TV_USERNAME = os.environ.get("TV_USERNAME")
TV_PASSWORD = os.environ.get("TV_PASSWORD")

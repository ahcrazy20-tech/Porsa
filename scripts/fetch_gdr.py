"""Round 6: download the CIB GDR (London) daily history to reports/research/cbkd.csv.
Runs in GitHub Actions (TradingView is not reachable from Claude's sandbox)."""
import sys
from pathlib import Path

from porsa.providers import get_provider

OUT = Path("reports/research/cbkd.csv")
p = get_provider()
for sym, ex in (("CBKD", "LSIN"), ("CBKD", "LSE"), ("CBKD", "LSX")):
    try:
        df = p.get_daily(sym, 3500, exchange=ex)
        if len(df) > 500:
            df.assign(source=f"{ex}:{sym}").to_csv(OUT, index=False)
            print(f"{ex}:{sym}: {len(df)} bars {df['date'].min()} .. {df['date'].max()}")
            sys.exit(0)
        print(f"{ex}:{sym}: only {len(df)} bars")
    except Exception as e:  # noqa: BLE001
        print(f"{ex}:{sym}: {e}")
sys.exit(1)

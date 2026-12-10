"""Phase 3b: strategy research.

panel.py      all stocks as wide tables (dates x symbols), jump-adjusted
strategies.py signal families (score, breakout, 52-week high, pullback, momentum rotation)
engine.py     portfolio simulator with Thndr costs, slippage and limit-lock rules
report.py     metrics, yearly table, benchmark comparison
runner.py     runs the experiment list on the development period, logs every
              variant, and runs the frozen finalists once on the holdout
"""

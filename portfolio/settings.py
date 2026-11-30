"""Paper portfolio -- fixed rules from PAPER_PLAN_2026-11.md (pre-registered
2026-11-24). DO NOT TUNE: any change here starts a new pre-registered test.

Alpaca PAPER only. Every broker call goes through alpaca_broker.AlpacaBroker,
whose guards (host == paper-api.alpaca.markets, account prefix "PA") are
untouched.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.environ.get("PORTFOLIO_STATE_DIR", os.path.join(ROOT, "state"))
LOG_DIR = os.environ.get("PORTFOLIO_LOG_DIR", os.path.join(ROOT, "logs"))

# -- sleeve allocations (fraction of ACCOUNT equity) ------------------------
ALLOC = {"qqq": 0.30, "momentum": 0.40, "btc": 0.15, "wheel": 0.15}

# -- 1. QQQ trend ------------------------------------------------------------
QQQ_SYMBOL = "QQQ"
QQQ_SMA_DAYS = 200
STOCK_CHECK_ET = (15, 50)        # check once a day at 15:50 ET
STOCK_WINDOW_LATEST_ET = (15, 58)  # a run that starts later than this skips
                                   # trading (market orders must fill before
                                   # the 16:00 close)

# -- 2. US 12-1 momentum -----------------------------------------------------
MOM_MIN_PRICE = 5.0
MOM_MIN_DOLLAR_VOL = 50_000_000
MOM_DV_DAYS = 50
MOM_TOP_FRACTION = 10            # top decile = len(eligible) // 10
MOM_MAX_NAMES = 30

# -- 3. BTC trend ------------------------------------------------------------
BTC_SYMBOL = "BTC/USD"
BTC_LOOKBACK_DAYS = 252          # pre-registered correction 2026-11-29: the
                                 # rule that passed research (sweep.py
                                 # c/c.shift(252) on 365-day BTC daily bars)
BTC_CHECK_UTC = (0, 10)

# -- benchmarks --------------------------------------------------------------
BENCH_SYMBOLS = ["QQQ", "SPY"]   # + BTC/USD + equal-weight eligible universe

# -- execution ---------------------------------------------------------------
FILL_TIMEOUT_S = 90
SIP_DELAY_MIN = 16               # free plan: SIP bars must end >= 15 min ago

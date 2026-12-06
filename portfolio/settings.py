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
STOCK_WINDOW_EARLIEST_ET = (15, 0)  # a run that starts earlier skips (logged)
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
BTC_WINDOW_LATEST_UTC = (2, 0)   # execution hygiene (2026-12-05), not a rule
                                 # change: a run starting outside
                                 # [00:10, 02:00) UTC skips trading and logs it
# Second-source price check (2026-12-05). The Alpaca crypto venue is thin
# (1-min bars with 0 volume), so its last trade can be stale. Before a BTC
# trade, the Alpaca price is compared with Coinbase + Kraken; more than
# BTC_XCHECK_TOL apart -> no trade (logged). No reference reachable -> trade
# on Alpaca alone, logged as unverified.
BTC_XCHECK_TOL = 0.02

# -- benchmarks --------------------------------------------------------------
BENCH_SYMBOLS = ["QQQ", "SPY"]   # + BTC/USD + equal-weight eligible universe

# -- execution ---------------------------------------------------------------
FILL_TIMEOUT_S = 90
SIP_DELAY_MIN = 16               # free plan: SIP bars must end >= 15 min ago

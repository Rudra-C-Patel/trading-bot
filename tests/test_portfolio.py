"""Paper portfolio (PAPER_PLAN_2026-11.md): signals, sizing, idempotency,
paper-only guards. No network: every broker is a fake."""

import os
import pathlib
import sys
from datetime import date

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import alpaca_broker                             # noqa: E402
import config                                    # noqa: E402,F401
from portfolio import execution as X             # noqa: E402
from portfolio import ledger, run                # noqa: E402
from portfolio import settings as S              # noqa: E402
from portfolio import signals as sig             # noqa: E402
from portfolio import wheel_sleeve               # noqa: E402


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(S, "LOG_DIR", str(tmp_path / "logs"))


# ---------------------------------------------------------------------------
# Rules are the pre-registered ones
# ---------------------------------------------------------------------------

def test_rules_match_plan():
    assert S.ALLOC == {"qqq": 0.30, "momentum": 0.40, "btc": 0.15,
                       "wheel": 0.15}
    assert abs(sum(S.ALLOC.values()) - 1) < 1e-12
    assert S.QQQ_SMA_DAYS == 200 and S.STOCK_CHECK_ET == (15, 50)
    assert (S.MOM_MIN_PRICE, S.MOM_MIN_DOLLAR_VOL, S.MOM_DV_DAYS,
            S.MOM_TOP_FRACTION, S.MOM_MAX_NAMES) == (5.0, 50e6, 50, 10, 30)
    assert S.BTC_LOOKBACK_DAYS == 252 and S.BTC_CHECK_UTC == (0, 10)


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------

def test_qqq_signal_uses_latest_price_inside_sma():
    hist = pd.Series([100.0] * 199)
    on, sma = sig.qqq_signal(hist, 120.0)
    assert on and sma == pytest.approx((199 * 100 + 120) / 200)
    on, sma = sig.qqq_signal(hist, 99.0)
    assert not on
    # only the last 199 completed closes count
    on, _ = sig.qqq_signal(pd.Series([1000.0] * 50 + [100.0] * 199), 100.5)
    assert on


def test_qqq_signal_equal_is_not_above():
    on, _ = sig.qqq_signal(pd.Series([100.0] * 199), 100.0)
    assert not on


def test_qqq_signal_needs_history():
    with pytest.raises(ValueError):
        sig.qqq_signal(pd.Series([100.0] * 198), 101.0)


def _daily(month_ends: dict[str, float], filler=1.0):
    """Daily closes on business days. Each month's last business day = the
    given value; every other day = filler (so only month-ends can matter)."""
    idx = pd.bdate_range("2025-10-01", "2026-11-24")
    s = pd.Series(filler, index=idx)
    for m, v in month_ends.items():
        days = idx[idx.to_period("M") == pd.Period(m)]
        s[days[-1]] = v
    return s


def test_momentum_12_1_skips_latest_month():
    # formation Nov-2026: score = Oct-2026 close / Nov-2025 close - 1
    a = _daily({"2025-11": 50.0, "2026-10": 100.0, "2025-12": 999.0})
    a[pd.Timestamp("2026-11-24")] = 1e6   # current month must be ignored
    b = _daily({"2025-11": 100.0, "2026-10": 50.0})
    sc = sig.momentum_12_1(pd.DataFrame({"A": a, "B": b}), date(2026, 11, 30))
    assert sc["A"] == pytest.approx(1.0)
    assert sc["B"] == pytest.approx(-0.5)


def test_momentum_12_1_missing_history_is_nan():
    a = _daily({"2025-11": 50.0, "2026-10": 100.0})
    b = a.copy()
    b[b.index < "2026-01-01"] = float("nan")
    sc = sig.momentum_12_1(pd.DataFrame({"A": a, "B": b}), date(2026, 11, 30))
    assert pd.isna(sc["B"]) and sc["A"] == pytest.approx(1.0)


def test_momentum_select_filters_and_decile():
    n = 100
    syms = [f"S{i:03d}" for i in range(n)]
    scores = pd.Series(range(n), index=syms, dtype=float)
    px = pd.Series(10.0, index=syms)
    dv = pd.Series(60e6, index=syms)
    px["S099"] = 5.0          # price must be > $5 (equal fails)
    dv["S098"] = 50e6         # $vol must be > $50M (equal fails)
    scores["S097"] = float("nan")
    top, el = sig.momentum_select(scores, px, dv)
    assert len(el) == 97 and "S099" not in el and "S098" not in el
    assert len(top) == 97 // 10 == 9
    assert top[0] == "S096" and top == sorted(top, key=lambda s: -scores[s])


def test_momentum_select_caps_at_30():
    syms = [f"S{i:03d}" for i in range(500)]
    top, el = sig.momentum_select(pd.Series(range(500), index=syms, dtype=float),
                                  pd.Series(10.0, index=syms),
                                  pd.Series(1e8, index=syms))
    assert len(el) == 500 and len(top) == 30


def test_btc_signal():
    assert sig.btc_signal(60_000, 59_999)
    assert not sig.btc_signal(59_525, 87_799)
    assert not sig.btc_signal(100, 100)
    with pytest.raises(ValueError):
        sig.btc_signal(0, 100)


def test_last_trading_day_nov_2026():
    days = [date(2026, 11, d) for d in (23, 24, 25, 27, 30)] + \
        [date(2026, 12, 1)]
    assert sig.is_last_trading_day(days, date(2026, 11, 30))
    assert not sig.is_last_trading_day(days, date(2026, 11, 27))
    assert not sig.is_last_trading_day(days, date(2026, 11, 26))  # holiday
    with pytest.raises(ValueError):
        sig.is_last_trading_day(days[:-1], date(2026, 11, 30))


# ---------------------------------------------------------------------------
# Sizing (fraction of ACCOUNT equity)
# ---------------------------------------------------------------------------

def test_target_qty_fraction_of_equity():
    assert sig.target_qty(100_000, 0.30, 600.0, False) == 50
    assert sig.target_qty(100_000, 0.30, 637.6, True) == pytest.approx(47.0514)
    assert sig.target_qty(100_000, 0.15, 59_525.49, True, 6) == \
        pytest.approx(0.251992)
    assert sig.target_qty(100_000, 0.30, 637.6, True) * 637.6 <= 30_000
    assert sig.target_qty(0, 0.3, 10, True) == 0


def test_trend_order_trades_only_on_flip():
    assert sig.trend_order(True, 0, 100_000, 0.3, 500, False) == ("buy", 60)
    assert sig.trend_order(True, 60, 100_000, 0.3, 500, False) is None
    assert sig.trend_order(False, 0, 100_000, 0.3, 500, False) is None
    assert sig.trend_order(False, 60, 100_000, 0.3, 500, False) == ("sell", 60)
    # equity growth while long never adds to the position
    assert sig.trend_order(True, 60, 200_000, 0.3, 500, False) is None


def test_momentum_orders_equal_weight_sells_first():
    held = {"OLD": 10.0, "KEEP": 5.0}
    top = ["KEEP", "NEW1", "NEW2", "NEW3"]
    prices = {"KEEP": 100.0, "NEW1": 50.0, "NEW2": 200.0, "NEW3": 1000.0,
              "OLD": 10.0}
    frac = {"KEEP": True, "NEW1": True, "NEW2": False, "NEW3": True}
    o = sig.momentum_orders(held, top, 100_000, prices, frac)
    sides = [x[1] for x in o]
    assert sides == sorted(sides, key=lambda s: s != "sell")   # sells first
    d = {x[0]: x for x in o}
    assert d["OLD"] == ("OLD", "sell", 10.0)
    assert d["KEEP"] == ("KEEP", "buy", 95.0)        # 10k target - 5 held
    assert d["NEW1"][2] == 200.0
    assert d["NEW2"][2] == 50.0                       # whole shares
    assert d["NEW3"][2] == 10.0
    spend = sum(q * prices[s] for s, side, q in o if side == "buy") \
        + held["KEEP"] * prices["KEEP"]
    assert spend <= 0.40 * 100_000 + 1e-6


def test_momentum_orders_empty_top_liquidates():
    assert sig.momentum_orders({"A": 3.0}, [], 1e5, {}, {}) == \
        [("A", "sell", 3.0)]


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

class FakeBroker:
    """In-memory Alpaca: enforces client_order_id uniqueness, fills market
    orders immediately at `px`, tracks positions."""
    base = "https://paper-api.alpaca.markets"

    def __init__(self, px=100.0, equity=100_000.0):
        self.px, self._equity = px, equity
        self.orders, self.positions, self.sent = {}, {}, 0

    def equity(self):
        return self._equity

    def place_market(self, symbol, qty, side, asset="stock",
                     client_order_id=None):
        if any(o["client_order_id"] == client_order_id
               for o in self.orders.values()):
            raise RuntimeError("client_order_id must be unique")
        self.sent += 1
        oid = f"id{len(self.orders)}"
        self.orders[oid] = {"id": oid, "client_order_id": client_order_id,
                            "symbol": symbol, "side": side, "qty": str(qty),
                            "status": "filled", "filled_qty": str(qty),
                            "filled_avg_price": str(self.px),
                            "submitted_at": f"2026-11-25T20:50:{len(self.orders):02d}Z"}
        k = symbol.replace("/", "")
        self.positions[k] = self.positions.get(k, 0) + \
            (qty if side == "buy" else -qty)
        return dict(self.orders[oid], status="accepted")

    def order_by_client_id(self, cid):
        return next((o for o in self.orders.values()
                     if o["client_order_id"] == cid), None)

    def get_order(self, oid):
        return self.orders[oid]

    def _get(self, url, **params):
        assert url.endswith("/v2/orders")
        return sorted(self.orders.values(), key=lambda o: o["submitted_at"])

    def all_positions(self):
        return {s: {"qty": q, "asset_class": "crypto" if s == "BTCUSD"
                    else "us_equity", "avg_entry_price": self.px}
                for s, q in self.positions.items() if q}


def _fresh():
    st = ledger.new_state()
    st["inception"] = {"date": "2026-11-25", "equity": 100_000.0}
    return st


def test_submit_twice_sends_once():
    b, st = FakeBroker(), _fresh()
    X.submit(b, st, "qqq", "QQQ", "buy", 47.0, "t", "2026-11-25", False)
    X.submit(b, st, "qqq", "QQQ", "buy", 47.0, "t", "2026-11-25", False)
    assert b.sent == 1


def test_lost_state_adopts_instead_of_resending():
    b = FakeBroker()
    X.submit(b, _fresh(), "qqq", "QQQ", "buy", 47.0, "t", "2026-11-25", False)
    st2 = _fresh()                                 # state file lost
    X.submit(b, st2, "qqq", "QQQ", "buy", 47.0, "t", "2026-11-25", False)
    assert b.sent == 1 and len(st2["orders"]) == 1


def test_fills_booked_exactly_once():
    b, st = FakeBroker(px=600.0), _fresh()
    X.submit(b, st, "qqq", "QQQ", "buy", 10.0, "t", "2026-11-25", False)
    X.settle(b, st, timeout_s=0)
    X.settle(b, st, timeout_s=0)
    assert st["sleeves"]["qqq"]["positions"] == {"QQQ": 10.0}
    assert st["sleeves"]["qqq"]["net_cash"] == -6000.0
    rows = open(ledger.trades_path()).read().strip().splitlines()
    assert len(rows) == 2                           # header + one fill
    assert ledger.sleeve_value(st, "qqq", {"QQQ": 610.0}) == \
        pytest.approx(30_000 - 6000 + 6100)


def test_adopt_broker_history_rebuilds_ledger():
    b, st = FakeBroker(px=50.0), _fresh()
    X.submit(b, st, "momentum", "AAPL", "buy", 4.0, "t", "2026-11-30", False)
    X.settle(b, st, timeout_s=0)
    st2 = _fresh()                                  # lost state
    X.adopt_broker_orders(b, st2, "2026-11-25T00:00:00Z")
    X.settle(b, st2, timeout_s=0)
    assert st2["sleeves"]["momentum"]["positions"] == {"AAPL": 4.0}
    X.check_positions(b, st2, {})                   # consistent: no raise


def test_position_mismatch_refuses_to_trade():
    b, st = FakeBroker(), _fresh()
    b.positions["QQQ"] = 5                          # unknown to the ledger
    with pytest.raises(X.PositionMismatch):
        X.check_positions(b, st, {})
    X.check_positions(b, st, {"QQQ": 5.0})          # unless wheel-assigned


def test_cid_roundtrip():
    c = X.cid_for("btc", "2026-11-26", "BTC/USD", "buy")
    assert c == "pp-btc-2026-11-26-BTCUSD-buy" and len(c) <= 128
    assert X.parse_cid(c) == {"sleeve": "btc", "date": "2026-11-26",
                              "sym": "BTCUSD", "side": "buy"}
    assert X.parse_cid("wheel-abc") is None


def test_btc_command_rerun_never_double_trades(monkeypatch):
    b = FakeBroker(px=90_000.0)
    monkeypatch.setattr(run, "_connect", lambda: b)
    monkeypatch.setattr(run.market, "btc_price_now", lambda _b: 90_000.0)
    monkeypatch.setattr(run.market, "btc_price_at",
                        lambda _b, ts: (60_000.0, "t"))
    monkeypatch.setattr(run.wheel_sleeve, "stock_positions", lambda: {})
    monkeypatch.setattr(run.market, "btc_reference_now", lambda: {})
    monkeypatch.setattr(run.market, "btc_reference_at", lambda ts: {})
    from datetime import datetime, timezone
    monkeypatch.setattr(run, "_utcnow", lambda: datetime(
        2026, 12, 4, 0, 15, tzinfo=timezone.utc))   # inside the BTC window
    args = type("A", (), {"dry_run": False})()
    run.cmd_btc(args)
    run.cmd_btc(args)                               # same UTC day
    assert b.sent == 1
    st = ledger.load()
    assert st["sleeves"]["btc"]["positions"]["BTC/USD"] == \
        pytest.approx(0.166666)
    # signal unchanged on a later day -> still no new order
    st["checks"]["btc"] = "2000-01-01"
    ledger.save(st)
    run.cmd_btc(args)
    assert b.sent == 1


def test_dry_run_sends_nothing():
    b, st = FakeBroker(), _fresh()
    X.submit(b, st, "qqq", "QQQ", "buy", 47.0, "t", "2026-11-25", True)
    assert b.sent == 0 and st["orders"] == {}


def test_equity_log_is_append_only_one_row_per_day():
    ledger.append_equity({"date": "2026-11-25", "total_equity": 1})
    assert ledger.equity_logged("2026-11-25")
    assert not ledger.equity_logged("2026-11-26")


# ---------------------------------------------------------------------------
# Wheel sleeve ceiling (15%) layered on the unchanged wheel rules
# ---------------------------------------------------------------------------

def test_wheel_sleeve_cap():
    orig = lambda eq, k, act, ex=0: 1           # noqa: E731
    empty = lambda: {"short_puts": {}, "stock": {}}  # noqa: E731
    capped = wheel_sleeve.sleeve_capped(orig, empty)
    assert capped(100_000, 85.0, 0) == 1        # $8.5k <= $15k budget
    assert capped(100_000, 160.0, 0) == 0       # $16k > $15k budget
    used = lambda: {"short_puts": {"INTC": {"strike": 85.0, "contracts": 1}},  # noqa: E731
                    "stock": {}}
    capped = wheel_sleeve.sleeve_capped(orig, used)
    assert capped(100_000, 60.0, 1) == 1        # 8.5k + 6k <= 15k
    assert capped(100_000, 70.0, 1) == 0        # 8.5k + 7k > 15k


def test_wheel_rules_unchanged():
    """The wheel sleeve runs the wheel rules as pre-registered."""
    import config
    assert (config.CSP_TARGET_DELTA, config.CC_TARGET_DELTA,
            config.MAX_DELTA_DISTANCE, config.TARGET_DTE, config.DTE_TOLERANCE,
            config.MAX_TICKER_EXPOSURE_PCT, config.MIN_CONCURRENT_TICKERS,
            config.MAX_SPREAD_PCT, config.MAX_REALIZED_VOL, config.ROLL_DTE,
            config.PUT_ROLL_TRIGGER_PCT, config.ROLL_MIN_CREDIT,
            config.REVIEW_DRAWDOWN_PCT, config.EMA_PERIOD, config.TREND_SMA) == \
        (0.30, 0.20, 0.08, 30, 12, 0.10, 3, 0.05, 0.60, 5, 0.02, 0.05, 0.15,
         21, 50)


# ---------------------------------------------------------------------------
# Wheel phantom-position bug fix: record a short put only on a confirmed fill
# ---------------------------------------------------------------------------

class FakeOptionBroker:
    def __init__(self, fills):                 # fills: list of (status, qty, px)
        self.fills, self.cancelled, self.placed = list(fills), [], []

    def spot(self, t):
        return 20.0

    def expirations(self, t):
        return ["2026-12-31"]

    def pick_by_delta(self, t, exp, spot, right, target):
        import wheel_bot
        return wheel_bot.OptionQuote(t, exp, 19.0, right, 0.50, 0.52, -0.30,
                                     handle="X")

    def quote(self, *a):
        return None

    def place_limit(self, q, side, n, px):
        self.placed.append((side, n, px))
        return "oid1"

    def fill_info(self, oid):
        return self.fills.pop(0) if len(self.fills) > 1 else self.fills[0]

    def cancel(self, oid):
        self.cancelled.append(oid)


@pytest.fixture
def wheel_env(monkeypatch, tmp_path):
    import wheel_bot
    from risk_manager import RiskManager
    monkeypatch.setattr(wheel_bot, "FILL_WAIT_S", 0)
    monkeypatch.setattr(wheel_bot, "FILL_POLL_S", 0)
    monkeypatch.setattr(wheel_bot, "next_earnings_dates", lambda t: [])
    monkeypatch.setattr(wheel_bot, "TRADES_CSV", str(tmp_path / "w.csv"))
    monkeypatch.setattr(wheel_bot, "RM",
                        RiskManager(state_file=str(tmp_path / "risk.json")))
    return wheel_bot


def _wstate():
    return {"short_puts": {}, "stock": {}, "short_calls": {},
            "review_flags": {}, "realized_pnl": 0.0}


def test_unfilled_csp_records_nothing_and_cancels(wheel_env):
    b, st = FakeOptionBroker([("new", 0, 0)]), _wstate()
    wheel_env._open_csp(b, st, "KO", 100_000, dry_run=False)
    assert st["short_puts"] == {}                     # no phantom position
    assert b.cancelled == ["oid1"]
    assert wheel_env.RM._load()["reservations"] == {}   # risk released
    assert not os.path.exists(wheel_env.TRADES_CSV)   # nothing logged


def test_filled_csp_recorded_at_fill_price(wheel_env, monkeypatch):
    monkeypatch.setattr(wheel_env, "FILL_WAIT_S", 5)   # allow one poll
    b, st = FakeOptionBroker([("new", 0, 0), ("filled", 1, 0.53)]), _wstate()
    wheel_env._open_csp(b, st, "KO", 100_000, dry_run=False)
    assert st["short_puts"]["KO"]["contracts"] == 1
    assert st["short_puts"]["KO"]["credit"] == 0.53
    assert b.cancelled == []


def test_partial_fill_records_only_filled_contracts(wheel_env):
    b = FakeOptionBroker([("partially_filled", 1, 0.51)])
    q = b.pick_by_delta("KO", "2026-12-31", 20, "P", 0.3)
    price, filled = wheel_env.sell_option(b, q, 3, "open_csp", dry_run=False)
    assert (price, filled) == (0.51, 1) and b.cancelled == ["oid1"]


def test_dry_run_places_nothing(wheel_env):
    b, st = FakeOptionBroker([("new", 0, 0)]), _wstate()
    wheel_env._open_csp(b, st, "KO", 100_000, dry_run=True)
    assert b.placed == [] and st["short_puts"] == {}


# ---------------------------------------------------------------------------
# Paper-only guards (alpaca_broker.py)
# ---------------------------------------------------------------------------

def _env(monkeypatch, base):
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    monkeypatch.setenv("ALPACA_BASE_URL", base)


@pytest.mark.parametrize("base", ["https://api.alpaca.markets",
                                  "https://paper-api.alpaca.markets.evil.com",
                                  "http://localhost:8080"])
def test_guard_refuses_non_paper_host(monkeypatch, base):
    _env(monkeypatch, base)
    with pytest.raises(SystemExit, match="REFUSED"):
        alpaca_broker.AlpacaBroker()


def _connect_with(monkeypatch, acct):
    _env(monkeypatch, "https://paper-api.alpaca.markets")
    b = alpaca_broker.AlpacaBroker()
    monkeypatch.setattr(b, "_get", lambda url, **p: acct)
    return b.connect()


def test_guard_refuses_live_account_number(monkeypatch):
    with pytest.raises(SystemExit, match="REFUSED"):
        _connect_with(monkeypatch, {"account_number": "123456789",
                                    "status": "ACTIVE",
                                    "options_trading_level": 3})


def test_guard_refuses_blocked_or_no_options(monkeypatch):
    with pytest.raises(SystemExit, match="REFUSED"):
        _connect_with(monkeypatch, {"account_number": "PA1", "status": "ACTIVE",
                                    "trading_blocked": True,
                                    "options_trading_level": 3})
    with pytest.raises(SystemExit, match="REFUSED"):
        _connect_with(monkeypatch, {"account_number": "PA1", "status": "ACTIVE",
                                    "options_trading_level": 0})


def test_guard_accepts_paper(monkeypatch):
    b = _connect_with(monkeypatch, {"account_number": "PA1", "status": "ACTIVE",
                                    "options_trading_level": 3})
    assert b.base == "https://paper-api.alpaca.markets"


def test_orders_only_go_to_verified_base(monkeypatch):
    _env(monkeypatch, "https://paper-api.alpaca.markets")
    b = alpaca_broker.AlpacaBroker()
    seen = []

    class R:
        status_code = 200

        def json(self):
            return {"id": "x", "status": "accepted"}

    monkeypatch.setattr(b.session, "post",
                        lambda url, **kw: seen.append((url, kw["json"])) or R())
    b.place_market("QQQ", 1, "buy", client_order_id="pp-qqq-x")
    assert seen[0][0] == "https://paper-api.alpaca.markets/v2/orders"
    assert seen[0][1]["client_order_id"] == "pp-qqq-x"


def test_portfolio_code_never_names_a_live_host_or_bypasses_broker():
    src = "".join(p.read_text() for p in (ROOT / "portfolio").glob("*.py"))
    assert "//api.alpaca.markets" not in src
    assert "requests.post" not in src and "session.post" not in src
    assert "AlpacaBroker()" in src     # runner always uses the guarded class

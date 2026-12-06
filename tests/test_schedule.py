"""Run windows, the run log, and the BTC second-source price check
(2026-12-05). No network: brokers and price sources are fakes.

Start times used below are the real GitHub Actions start times of the
paper-stocks / paper-btc jobs, 2026-12-01 .. 2026-12-05."""

import csv
import os
import pathlib
import sys
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from portfolio import ledger, market, run                 # noqa: E402
from portfolio import schedule as W                       # noqa: E402
from portfolio import settings as S                       # noqa: E402
from portfolio import signals as sig                      # noqa: E402

from test_portfolio import FakeBroker                     # noqa: E402

ET = ZoneInfo("America/New_York")
UTC = timezone.utc


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(S, "LOG_DIR", str(tmp_path / "logs"))


def _et(s):
    return datetime.fromisoformat(s).replace(tzinfo=ET)


def _utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _log():
    p = W.run_log_path()
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


# ---------------------------------------------------------------------------
# windows
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("t,want", [
    ("2026-12-01T04:00:22", "skip_early"),   # 11-30's trigger, 12.7 h late
    ("2026-12-02T10:41:09", "skip_early"),   # 12-01's trigger, 19.4 h late
    ("2026-12-03T14:59:59", "skip_early"),
    ("2026-12-03T15:00:00", "wait"),
    ("2026-12-03T15:13:34", "wait"),         # the one on-time run
    ("2026-12-03T15:49:59", "wait"),
    ("2026-12-03T15:50:00", "now"),
    ("2026-12-03T15:58:59", "now"),
    ("2026-12-03T15:59:00", "skip_late"),
    ("2026-12-04T20:55:27", "skip_late"),    # the 20:55 ET run
])
def test_stock_window(t, want):
    assert W.stock_window(_et(t)) == want


@pytest.mark.parametrize("t,want", [
    ("2026-12-01T00:09:59", "skip_early"),
    ("2026-12-01T00:10:00", "now"),
    ("2026-12-04T00:54:46", "now"),
    ("2026-12-04T01:59:59", "now"),
    ("2026-12-04T02:00:00", "skip_late"),
    ("2026-12-01T15:52:44", "skip_late"),    # real late BTC starts
    ("2026-12-02T21:23:42", "skip_late"),
    ("2026-12-05T07:27:54", "skip_late"),
])
def test_btc_window(t, want):
    assert W.btc_window(_utc(t)) == want


def test_missed_days():
    days = [date(2026, 12, d) for d in (1, 2, 3, 4, 7)]
    assert W.missed_days(days, "2026-12-03", date(2026, 12, 7), "2026-12-01") \
        == [date(2026, 12, 4)]
    assert W.missed_days(days, None, date(2026, 12, 3), "2026-12-01") \
        == [date(2026, 12, 1), date(2026, 12, 2)]
    assert W.missed_days(days, None, date(2026, 12, 3), None) == []


def test_run_log_appends_and_dry_run_writes_nothing():
    W.log_run("stocks", _et("2026-12-04T20:55:27"), "skip_late", "x",
              dry_run=True)
    assert _log() == []
    W.log_run("stocks", _et("2026-12-04T20:55:27"), "skip_late", "x")
    W.log_run("btc", _utc("2026-12-05T07:27:54"), "skip_late", "y")
    rows = _log()
    assert [r["action"] for r in rows] == ["skip_late", "skip_late"]
    assert rows[0]["local_time"] == "2026-12-04T20:55:27-05:00"


# ---------------------------------------------------------------------------
# cmd_stocks: a run outside its window never trades, and it is logged
# ---------------------------------------------------------------------------

DAYS = [{"date": f"2026-12-{d:02d}"} for d in (1, 2, 3, 4, 7, 31)] + \
    [{"date": "2027-01-04"}]


@pytest.fixture
def stocks_env(monkeypatch):
    b = FakeBroker(px=650.0)
    calls = {"qqq": 0, "wheel": 0, "equity_rows": 0, "slept": 0}
    monkeypatch.setattr(run, "_connect", lambda: b)
    monkeypatch.setattr(run.market, "calendar", lambda _b, s, e: DAYS)
    monkeypatch.setattr(run.market, "clock", lambda _b: {"is_open": True})
    monkeypatch.setattr(run.wheel_sleeve, "stock_positions", lambda: {})
    monkeypatch.setattr(run, "qqq_sleeve",
                        lambda *a, **k: calls.__setitem__("qqq",
                                                          calls["qqq"] + 1))
    monkeypatch.setattr(run.wheel_sleeve, "run",
                        lambda dry: calls.__setitem__("wheel",
                                                      calls["wheel"] + 1) or [])
    monkeypatch.setattr(run, "log_equity",
                        lambda *a, **k: calls.__setitem__(
                            "equity_rows", calls["equity_rows"] + 1))
    monkeypatch.setattr(run, "_sleep_until",
                        lambda t: calls.__setitem__("slept", calls["slept"] + 1))
    monkeypatch.setattr(run.X, "settle", lambda *a, **k: [])

    def at(t):
        monkeypatch.setattr(run.market, "now_et", lambda: _et(t))
        run.cmd_stocks(type("A", (), {"dry_run": False,
                                      "preview_momentum": False})())
    return b, calls, at


def test_stocks_late_start_skips_and_logs(stocks_env):
    b, calls, at = stocks_env
    at("2026-12-04T20:55:27")
    assert calls["qqq"] == calls["wheel"] == 0 and b.sent == 0
    assert "qqq" not in ledger.load()["checks"]      # still pending
    (row,) = _log()
    assert row["action"] == "skip_late" and "NOT trading" in row["detail"]
    assert calls["equity_rows"] == 1                 # P&L row still written


def test_stocks_early_start_skips_and_logs(stocks_env):
    b, calls, at = stocks_env
    at("2026-12-01T04:00:22")
    assert calls["qqq"] == calls["wheel"] == calls["equity_rows"] == 0
    assert [r["action"] for r in _log()] == ["skip_early"]


def test_stocks_retry_inside_window_trades_once(stocks_env):
    b, calls, at = stocks_env
    st = ledger.new_state()
    st["inception"] = {"date": "2026-12-01", "equity": 100_000.0}
    ledger.save(st)
    at("2026-12-04T14:20:00")            # wrong-DST twin: skip
    at("2026-12-04T15:20:00")            # in window: waits, then checks
    at("2026-12-04T15:35:00")            # retry trigger: idempotent
    at("2026-12-04T20:55:27")            # very late trigger: idempotent
    assert calls["qqq"] == 1 and calls["wheel"] == 1 and calls["slept"] == 1
    assert ledger.load()["checks"]["qqq"] == "2026-12-04"
    acts = [r["action"] for r in _log()]
    assert acts == ["skip_early", "missed_days", "checked", "idempotent",
                    "idempotent"]
    assert _log()[1]["detail"] == "2026-12-01 2026-12-02 2026-12-03"


def test_stocks_not_a_trading_day_logged(stocks_env):
    _, calls, at = stocks_env
    at("2026-12-05T15:20:00")            # Saturday
    assert calls["qqq"] == 0
    assert [r["action"] for r in _log()] == ["not_trading_day"]


# ---------------------------------------------------------------------------
# cmd_btc: window + second-source price check
# ---------------------------------------------------------------------------

@pytest.fixture
def btc_env(monkeypatch):
    b = FakeBroker(px=90_000.0)
    refs = {"now": {"coinbase": 90_100.0, "kraken": 89_950.0},
            "then": {"coinbase": 60_050.0}}
    monkeypatch.setattr(run, "_connect", lambda: b)
    monkeypatch.setattr(run.market, "btc_price_now", lambda _b: 90_000.0)
    monkeypatch.setattr(run.market, "btc_price_at",
                        lambda _b, ts: (60_000.0, "t"))
    monkeypatch.setattr(run.market, "btc_reference_now",
                        lambda: refs["now"])
    monkeypatch.setattr(run.market, "btc_reference_at",
                        lambda ts: refs["then"])
    monkeypatch.setattr(run.wheel_sleeve, "stock_positions", lambda: {})

    def at(t):
        monkeypatch.setattr(run, "_utcnow", lambda: _utc(t))
        run.cmd_btc(type("A", (), {"dry_run": False})())
    return b, refs, at


def test_btc_late_start_skips_and_logs(btc_env):
    b, _, at = btc_env
    at("2026-12-05T07:27:54")
    assert b.sent == 0
    assert "btc" not in ledger.load()["checks"]
    (row,) = _log()
    assert row["job"] == "btc" and row["action"] == "skip_late"


def test_btc_in_window_trades_once_with_verified_price(btc_env):
    b, _, at = btc_env
    at("2026-12-04T00:54:46")
    at("2026-12-04T01:28:11")            # backup trigger: idempotent
    assert b.sent == 1
    rows = _log()
    assert [r["action"] for r in rows] == ["checked", "idempotent"]
    assert "ordered buy" in rows[0]["detail"] and "UNVERIFIED" not in \
        rows[0]["detail"]


def test_btc_price_mismatch_blocks_trade(btc_env):
    b, refs, at = btc_env
    refs["now"] = {"coinbase": 75_000.0, "kraken": 75_100.0}   # Alpaca +20%
    at("2026-12-04T00:54:46")
    assert b.sent == 0
    (row,) = _log()
    assert row["action"] == "skip_price_mismatch"


def test_btc_lookback_price_mismatch_blocks_trade(btc_env):
    b, refs, at = btc_env
    refs["then"] = {"coinbase": 95_000.0}       # bad 252d-ago bar
    at("2026-12-04T00:54:46")
    assert b.sent == 0 and _log()[0]["action"] == "skip_price_mismatch"


def test_btc_no_reference_trades_but_flags_unverified(btc_env):
    b, refs, at = btc_env
    refs["now"], refs["then"] = {}, {}
    at("2026-12-04T00:54:46")
    assert b.sent == 1 and "UNVERIFIED" in _log()[0]["detail"]


# ---------------------------------------------------------------------------
# price check units, with the real 2026-12 numbers
# ---------------------------------------------------------------------------

def test_crosscheck_real_dec_prices_ok():
    # logged Alpaca px vs Coinbase 1-min close at the same minute
    assert sig.price_crosscheck(52_001.569, {"coinbase": 52_263.59})[0] == "ok"
    assert sig.price_crosscheck(43_295.8, {"coinbase": 43_155.20})[0] == "ok"
    assert sig.price_crosscheck(66_554.083, {"coinbase": 66_613.24})[0] == "ok"


def test_crosscheck_median_and_mismatch():
    st, d = sig.price_crosscheck(100.0, {"a": 97.0, "b": 99.0, "c": 150.0})
    assert st == "ok" and "ref median 99.00" in d
    assert sig.price_crosscheck(103.0, {"a": 100.0})[0] == "mismatch"
    assert sig.price_crosscheck(100.0, {})[0] == "unverified"


def test_reference_fetchers_parse_and_tolerate_failures():
    def fetch(url):
        if "ticker" in url:
            return {"price": "43911.35"}
        if "kraken" in url:
            return {"error": [], "result": {"XXBTZUSD": {"c": ["43898.1", "0"]}}}
        if "candles" in url:
            return [[1796435760, 1, 2, 3, 43155.2, 9],
                    [1796435700, 1, 2, 3, 43152.17, 9],
                    [1796435820, 1, 2, 3, 99999.0, 9]]   # after ts: ignored
        raise AssertionError(url)
    assert market.btc_reference_now(fetch) == {"coinbase": 43911.35,
                                               "kraken": 43898.1}
    ts = datetime.fromtimestamp(1796435760 + 30, UTC)
    assert market.btc_reference_at(ts, fetch) == {"coinbase": 43155.2}

    def boom(url):
        raise OSError("blocked")
    assert market.btc_reference_now(boom) == {}
    assert market.btc_reference_at(ts, boom) == {}

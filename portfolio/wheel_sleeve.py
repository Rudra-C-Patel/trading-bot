"""Wheel sleeve (15%): runs the existing wheel_bot UNCHANGED (scan, then
update) on Alpaca paper. This module edits no wheel rule. It only:
  * points wheel_bot's state/risk files at state/ (data/ is git-ignored and
    would not survive a GitHub Actions run). It does this by setting module
    attributes, not by editing wheel_bot.py;
  * adds the plan's sleeve ceiling: total wheel collateral (short-put
    strikes x 100 x contracts + assigned stock at basis) stays at or under
    ALLOC['wheel'] x account equity. The wheel's own 10% per-ticker cap and
    MIN_CONCURRENT_TICKERS rule still apply first;
  * records the ids of orders the wheel places, so fills land in trades.csv.
"""
from __future__ import annotations

import os
from argparse import Namespace

import config
from alpaca_broker import AlpacaBroker

from . import settings as S


def wheel_collateral(wstate: dict) -> float:
    c = sum(p["strike"] * config.CONTRACT_MULTIPLIER * p["contracts"]
            for p in wstate.get("short_puts", {}).values())
    c += sum(s["basis"] * s["shares"] for s in wstate.get("stock", {}).values())
    return c


def sleeve_capped(orig, load_state):
    """Wrap wheel_bot.max_new_contracts with the 15% sleeve budget."""
    def capped(equity, strike, active_tickers, existing_ticker_contracts=0):
        n = orig(equity, strike, active_tickers, existing_ticker_contracts)
        room = S.ALLOC["wheel"] * equity - wheel_collateral(load_state())
        per = strike * config.CONTRACT_MULTIPLIER
        fit = int(room // per) if room > 0 and per > 0 else 0
        if fit < n:
            print(f"  wheel sleeve cap: {n} -> {fit} contract(s) "
                  f"(budget ${S.ALLOC['wheel'] * equity:,.0f}, "
                  f"room ${max(room, 0):,.0f})")
        return max(0, min(n, fit))
    return capped


class RecordingAlpacaBroker(AlpacaBroker):
    """Same guarded broker. It also remembers the ids of the orders it places."""
    placed: list[str] = []

    def place_limit(self, q, side, contracts_n, limit_price):
        oid = super().place_limit(q, side, contracts_n, limit_price)
        RecordingAlpacaBroker.placed.append(oid)
        return oid


def wheel_files():
    return (os.path.join(S.STATE_DIR, "wheel_state.json"),
            os.path.join(S.STATE_DIR, "risk_state.json"),
            os.path.join(S.LOG_DIR, "wheel_bot_trades.csv"))


def stock_positions() -> dict[str, float]:
    import json
    p = wheel_files()[0]
    if not os.path.exists(p):
        return {}
    with open(p) as f:
        w = json.load(f)
    return {t: float(s["shares"]) for t, s in w.get("stock", {}).items()}


def run(dry_run: bool) -> list[str]:
    """wheel_bot scan + update. Returns the ids of orders placed."""
    os.environ["WHEEL_BROKER"] = "alpaca"
    config.BROKER = "alpaca"
    import wheel_bot
    from risk_manager import RiskManager
    state_file, risk_file, trades_csv = wheel_files()
    os.makedirs(S.STATE_DIR, exist_ok=True)
    os.makedirs(S.LOG_DIR, exist_ok=True)
    wheel_bot.STATE_FILE = state_file
    wheel_bot.TRADES_CSV = trades_csv
    wheel_bot.RM = RiskManager(state_file=risk_file)
    if not getattr(wheel_bot.max_new_contracts, "_sleeve_capped", False):
        capped = sleeve_capped(wheel_bot.max_new_contracts,
                               wheel_bot.load_state)
        capped._sleeve_capped = True
        wheel_bot.max_new_contracts = capped
    wheel_bot.get_broker = RecordingAlpacaBroker
    RecordingAlpacaBroker.placed = []
    # scan always runs first, so update never acts on stale candidates
    wheel_bot.cmd_scan(Namespace())
    wheel_bot.cmd_update(Namespace(dry_run=dry_run))
    return list(RecordingAlpacaBroker.placed)

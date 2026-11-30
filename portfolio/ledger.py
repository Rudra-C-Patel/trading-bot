"""Portfolio state + append-only CSV logs.

The Alpaca account is one pool; sleeves are a virtual ledger built from
fills. Sleeve equity = allocation x inception equity + net cash from the
sleeve's fills + mark-to-market of its positions. The wheel sleeve is the
residual (account equity - the three ledger sleeves), so its option P&L is
captured without re-pricing option positions.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone

from . import settings as S

LEDGER_SLEEVES = ("qqq", "momentum", "btc")

TRADE_FIELDS = ["time_utc", "sleeve", "symbol", "side", "qty", "fill_price",
                "reason", "order_id", "client_order_id"]
EQUITY_FIELDS = ["date", "time_utc", "total_equity", "qqq", "momentum", "btc",
                 "wheel", "qqq_px", "spy_px", "btc_px", "bench_qqq",
                 "bench_spy", "bench_btc", "bench_wheel_spy", "bench_ew_eligible", "ew_members"]


def state_path() -> str:
    return os.path.join(S.STATE_DIR, "portfolio_state.json")


def trades_path() -> str:
    return os.path.join(S.LOG_DIR, "trades.csv")


def equity_path() -> str:
    return os.path.join(S.LOG_DIR, "daily_equity.csv")


def new_state() -> dict:
    return {"version": 1, "inception": None,
            "sleeves": {s: {"positions": {}, "net_cash": 0.0}
                        for s in LEDGER_SLEEVES},
            "orders": {}, "checks": {}, "momentum": {}, "bench": {}}


def load() -> dict:
    p = state_path()
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return new_state()


def save(state: dict):
    os.makedirs(S.STATE_DIR, exist_ok=True)
    p = state_path()
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2, sort_keys=True, default=str)
    os.replace(tmp, p)


def _append(path: str, fields: list[str], row: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in fields})


def book_fill(state: dict, order: dict, filled_qty: float, avg_price: float):
    """Book the not-yet-booked part of an order's fill, exactly once.
    `order` is the state["orders"][cid] record (mutated)."""
    new_qty = round(filled_qty - order.get("booked_qty", 0.0), 9)
    if new_qty <= 0:
        return 0.0
    sleeve, sym, side = order["sleeve"], order["symbol"], order["side"]
    sign = 1 if side == "buy" else -1
    if sleeve in LEDGER_SLEEVES:
        sl = state["sleeves"][sleeve]
        pos = round(sl["positions"].get(sym, 0.0) + sign * new_qty, 9)
        if abs(pos) < 1e-9:
            sl["positions"].pop(sym, None)
        else:
            sl["positions"][sym] = pos
        sl["net_cash"] = round(sl["net_cash"] - sign * new_qty * avg_price, 6)
    order["booked_qty"] = round(order.get("booked_qty", 0.0) + new_qty, 9)
    _append(trades_path(), TRADE_FIELDS, {
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sleeve": sleeve, "symbol": sym, "side": side, "qty": new_qty,
        "fill_price": avg_price, "reason": order.get("reason", ""),
        "order_id": order.get("id", ""), "client_order_id": order.get("cid", "")})
    return new_qty


def sleeve_value(state: dict, sleeve: str, prices: dict[str, float]) -> float:
    inc = state["inception"]
    sl = state["sleeves"][sleeve]
    mtm = sum(q * prices[s] for s, q in sl["positions"].items())
    return inc["equity"] * S.ALLOC[sleeve] + sl["net_cash"] + mtm


def equity_logged(date_str: str) -> bool:
    p = equity_path()
    if not os.path.exists(p):
        return False
    with open(p) as f:
        return any(r["date"] == date_str for r in csv.DictReader(f))


def append_equity(row: dict):
    _append(equity_path(), EQUITY_FIELDS, row)

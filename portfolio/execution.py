"""Idempotent order submission + fill settlement (Alpaca PAPER, via the
guarded AlpacaBroker).

Idempotency has three layers:
  1. Each order gets a deterministic client_order_id
     pp-{sleeve}-{trade date}-{symbol}-{side}. If state already holds it,
     the order is never re-sent.
  2. Before sending, the broker is asked for that id. If the order exists
     (e.g. the state file was lost after a crash), it is adopted, not resent.
     Alpaca itself also rejects a duplicate client_order_id.
  3. Every run first adopts any pp-* order the broker knows that state does
     not, then checks ledger positions against broker positions. On a
     mismatch it refuses to trade.
Fills are booked once per order, using the booked_qty high-water mark.
"""
from __future__ import annotations

import time
from datetime import datetime

from . import ledger
from . import settings as S

CID_PREFIX = "pp-"
TERMINAL = {"filled", "canceled", "expired", "rejected", "replaced"}


class PositionMismatch(RuntimeError):
    pass


def norm_symbol(sym: str) -> str:
    return "BTC/USD" if sym in ("BTCUSD", "BTC/USD") else sym


def cid_for(sleeve: str, trade_date: str, symbol: str, side: str) -> str:
    return (f"{CID_PREFIX}{sleeve}-{trade_date}-"
            f"{symbol.replace('/', '').replace('.', '_')}-{side}")


def parse_cid(cid: str) -> dict | None:
    """pp-{sleeve}-{YYYY-MM-DD}-{sym}-{side} -> parts, else None."""
    if not cid or not cid.startswith(CID_PREFIX):
        return None
    parts = cid[len(CID_PREFIX):].split("-")
    if len(parts) != 6:
        return None
    sleeve, y, m, d, sym, side = parts
    return {"sleeve": sleeve, "date": f"{y}-{m}-{d}", "sym": sym, "side": side}


def _record(state, cid, sleeve, symbol, side, qty, reason, o):
    state["orders"][cid] = {
        "cid": cid, "id": o.get("id", ""), "sleeve": sleeve,
        "symbol": norm_symbol(symbol), "side": side, "qty": float(qty),
        # always "new": settle() must poll it once and book its fills, even
        # if the broker already reports it filled (adopted orders)
        "reason": reason, "status": "new",
        "submitted": o.get("submitted_at") or datetime.utcnow().isoformat(),
        "booked_qty": 0.0}


def submit(b, state: dict, sleeve: str, symbol: str, side: str, qty: float,
           reason: str, trade_date: str, dry_run: bool,
           asset: str = "stock") -> str | None:
    """Send one market order at most once per (sleeve, date, symbol, side).
    Persists state right after the broker accepts it."""
    cid = cid_for(sleeve, trade_date, symbol, side)
    tag = "DRY-RUN " if dry_run else ""
    if cid in state["orders"]:
        print(f"  SKIP {cid}: already submitted (idempotent re-run)")
        return None
    print(f"  {tag}{side.upper()} {qty} {symbol} [{sleeve}] -- {reason}")
    if dry_run:
        return None
    existing = b.order_by_client_id(cid)
    if existing is not None:
        print(f"  ADOPT {cid}: order already at broker; not resending")
        o = existing
    else:
        o = b.place_market(symbol, qty, side, asset=asset, client_order_id=cid)
    _record(state, cid, sleeve, symbol, side, qty, reason, o)
    ledger.save(state)
    return cid


def track_external(state: dict, sleeve: str, order: dict, reason: str):
    """Register an order placed by other code (the wheel) for fill logging."""
    key = f"{sleeve}-{order['id']}"
    if key not in state["orders"]:
        _record(state, key, sleeve, order["symbol"], order["side"],
                float(order.get("qty") or 0), reason, order)
        ledger.save(state)


def settle(b, state: dict, timeout_s: float = S.FILL_TIMEOUT_S,
           poll_s: float = 2.0) -> list[dict]:
    """Poll non-terminal orders until they are terminal or the timeout hits.
    Book any new fill quantity. Returns the orders still open."""
    deadline = time.time() + timeout_s
    while True:
        open_ = [o for o in state["orders"].values()
                 if o["status"] not in TERMINAL]
        for o in open_:
            live = b.get_order(o["id"])
            o["status"] = live.get("status", o["status"])
            fq = float(live.get("filled_qty") or 0)
            if fq > o.get("booked_qty", 0):
                n = ledger.book_fill(state, o, fq,
                                     float(live["filled_avg_price"]))
                print(f"  FILL {o['sleeve']} {o['side']} {n} {o['symbol']} "
                      f"@ {float(live['filled_avg_price']):,.4f}")
        ledger.save(state)
        still = [o for o in state["orders"].values()
                 if o["status"] not in TERMINAL]
        if not still or time.time() >= deadline:
            return still
        time.sleep(poll_s)


def adopt_broker_orders(b, state: dict, since_iso: str):
    """Pull every pp-* order since `since_iso` that state does not know.
    This rebuilds the ledger if the state file was lost."""
    after = since_iso
    known = set(state["orders"])
    while True:
        batch = b._get(b.base + "/v2/orders", status="all", after=after,
                       direction="asc", limit=500)
        if not batch:
            return
        for o in batch:
            p = parse_cid(o.get("client_order_id", ""))
            if p and o["client_order_id"] not in known:
                print(f"  ADOPT {o['client_order_id']} from broker history")
                _record(state, o["client_order_id"], p["sleeve"], o["symbol"],
                        o["side"], float(o.get("qty") or 0),
                        "adopted from broker history", o)
                known.add(o["client_order_id"])
        if len(batch) < 500:
            return
        after = batch[-1]["submitted_at"]


def check_positions(b, state: dict, wheel_stock: dict[str, float]):
    """Broker positions must equal ledger sleeves + wheel-assigned stock."""
    broker = {}
    for sym, p in b.all_positions().items():
        if p["asset_class"] in ("us_equity", "crypto"):
            broker[norm_symbol(sym)] = p["qty"]
    expect: dict[str, float] = {}
    for sl in ledger.LEDGER_SLEEVES:
        for sym, q in state["sleeves"][sl]["positions"].items():
            expect[sym] = expect.get(sym, 0.0) + q
    for sym, q in wheel_stock.items():
        expect[sym] = expect.get(sym, 0.0) + q
    # Crypto fees are taken in the asset itself, so the broker can hold
    # slightly less BTC than the filled qty. Sync the BTC sleeve to the
    # broker when the difference is fee-sized (< 1%).
    led_btc = state["sleeves"]["btc"]["positions"].get("BTC/USD", 0.0)
    brk_btc = broker.get("BTC/USD", 0.0)
    if led_btc > 0 and brk_btc > 0 and led_btc != brk_btc \
            and abs(brk_btc / led_btc - 1) < 0.01:
        print(f"  BTC fee adjust: ledger {led_btc} -> broker {brk_btc}")
        state["sleeves"]["btc"]["positions"]["BTC/USD"] = brk_btc
        expect["BTC/USD"] = brk_btc
    bad = {s: (expect.get(s, 0.0), broker.get(s, 0.0))
           for s in set(expect) | set(broker)
           if abs(expect.get(s, 0.0) - broker.get(s, 0.0)) > 1e-6}
    if bad:
        raise PositionMismatch(
            "ledger vs broker position mismatch (expected, broker): "
            f"{bad} -- refusing to trade until reconciled")

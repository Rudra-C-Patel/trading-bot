"""Paper portfolio runner -- PAPER_PLAN_2026-11.md. Alpaca PAPER only.

    python -m portfolio.run stocks [--dry-run] [--preview-momentum]
        15:50 ET weekday job: QQQ trend, momentum rebalance on the last
        trading day of the month, the wheel, then the daily equity row.
        A scheduled run that starts 15:00-15:50 ET precomputes, then sleeps
        to 15:50. A run starting before 15:00 ET (the DST twin cron) exits.
        A run starting after 15:58 ET skips trading. Every outcome is
        appended to logs/run_log.csv (portfolio/schedule.py).
    python -m portfolio.run btc [--dry-run]      00:10 UTC daily BTC check
        (long when price > price 252 days ago); a run starting outside
        00:10-02:00 UTC skips trading (logged). The Alpaca price is
        cross-checked against Coinbase/Kraken before any BTC trade.
    python -m portfolio.run status               sleeves, positions, P&L

--dry-run works on a throwaway copy of state/ and logs/ and sends no orders.
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from alpaca_broker import AlpacaBroker

from . import execution as X
from . import ledger, market
from . import schedule as W
from . import settings as S
from . import signals as sig
from . import wheel_sleeve


# -- helpers -------------------------------------------------------------------

def _dry_sandbox():
    """Point state/ and logs/ at temp copies so a dry run mutates nothing."""
    tmp = tempfile.mkdtemp(prefix="portfolio-dry-")
    for name, attr in (("state", "STATE_DIR"), ("logs", "LOG_DIR")):
        src, dst = getattr(S, attr), os.path.join(tmp, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            os.makedirs(dst)
        setattr(S, attr, dst)
    print(f"[dry-run] sandbox {tmp} -- no orders will be sent")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _connect():
    b = AlpacaBroker().connect()      # paper host + PA* account guards
    return b


def _prepare(b, state: dict, dry_run: bool):
    """Adopt broker-side pp-* orders, settle anything open, check positions."""
    since = (state["inception"] or {}).get("date") or \
        (date.today() - timedelta(days=7)).isoformat()
    X.adopt_broker_orders(b, state, f"{since}T00:00:00Z")
    X.settle(b, state, timeout_s=0)
    X.check_positions(b, state, wheel_sleeve.stock_positions())
    if state["inception"] is None:
        eq = b.equity()
        state["inception"] = {"date": market.now_et().date().isoformat(),
                              "equity": eq}
        print(f"Inception: equity ${eq:,.2f} -> sleeves "
              + ", ".join(f"{k} ${eq * v:,.0f}" for k, v in S.ALLOC.items()))
    ledger.save(state)


def _trading_days(b, start: date, days: int = 45) -> list[dict]:
    return market.calendar(b, start, start + timedelta(days=days))


def _sleep_until(t: datetime):
    s = (t - market.now_et()).total_seconds()
    if s > 0:
        print(f"Waiting {s / 60:.1f} min until {t:%H:%M} ET ...", flush=True)
        time.sleep(s)


# -- sleeves -------------------------------------------------------------------

def qqq_sleeve(b, state, today: str, dry_run: bool):
    bars = market.daily_bars(b, [S.QQQ_SYMBOL],
                             date.today() - timedelta(days=400))[S.QQQ_SYMBOL]
    px = market.latest_prices(b, [S.QQQ_SYMBOL])[S.QQQ_SYMBOL]
    on, sma = sig.qqq_signal(bars["close"], px)
    held = state["sleeves"]["qqq"]["positions"].get(S.QQQ_SYMBOL, 0.0)
    print(f"QQQ trend: latest {px:.2f} vs SMA200 {sma:.2f} -> "
          f"{'LONG' if on else 'CASH'}; sleeve holds {held}")
    frac = bool(b._get(b.base + f"/v2/assets/{S.QQQ_SYMBOL}")["fractionable"])
    o = sig.trend_order(on, held, b.equity(), S.ALLOC["qqq"], px, frac)
    if o is None:
        print("  no trade (signal unchanged)")
        return
    side, qty = o
    X.submit(b, state, "qqq", S.QQQ_SYMBOL, side, qty,
             f"QQQ {px:.2f} {'>' if on else '<='} SMA200 {sma:.2f}",
             today, dry_run)


def momentum_prepare(b, asof: date) -> dict:
    """Heavy, price-independent part: universe, bars, 12-1 scores, $vol."""
    assets = market.us_equity_assets(b)
    uni = market.momentum_universe(assets)
    print(f"Momentum: universe {len(uni)} US common stocks; fetching bars ...",
          flush=True)
    start = (pd.Period(asof, "M") - 13).start_time.date()
    bars = market.daily_bars(b, uni, start)
    if len(bars) < 0.5 * len(uni):
        raise RuntimeError(f"bars for only {len(bars)}/{len(uni)} symbols -- "
                           "refusing to rank a gutted universe")
    closes = pd.DataFrame({s: d["close"] for s, d in bars.items()})
    dv = pd.Series({s: (d["close"] * d["volume"]).iloc[-S.MOM_DV_DAYS:].mean()
                    for s, d in bars.items() if len(d) >= S.MOM_DV_DAYS})
    scores = sig.momentum_12_1(closes, asof)
    cand = sorted(set(dv[dv > S.MOM_MIN_DOLLAR_VOL].index)
                  & set(scores.dropna().index))
    print(f"  {len(bars)} with bars; {len(cand)} pass $vol>$50M with a score")
    return {"assets": assets, "scores": scores, "dv": dv, "cand": cand}


def momentum_sleeve(b, state, prep: dict, today: str, dry_run: bool,
                    preview: bool = False):
    latest = pd.Series(market.latest_prices(b, prep["cand"]))
    top, eligible = sig.momentum_select(prep["scores"].reindex(prep["cand"]),
                                        latest, prep["dv"].reindex(prep["cand"]))
    print(f"Momentum: {len(eligible)} eligible -> top {len(top)} "
          f"(decile {len(eligible) // S.MOM_TOP_FRACTION}, cap "
          f"{S.MOM_MAX_NAMES})")
    for s in top:
        print(f"    {s:<6} 12-1 {prep['scores'][s]:+.1%}  px {latest[s]:.2f}")
    equity = b.equity()
    held = dict(state["sleeves"]["momentum"]["positions"])
    frac = {s: prep["assets"].get(s, {}).get("fractionable", False)
            for s in set(top) | set(held)}
    orders = sig.momentum_orders(held, top, equity, latest.to_dict(), frac)
    done = {o["symbol"] for o in state["orders"].values()
            if o["sleeve"] == "momentum" and o["cid"].startswith(
                f"{X.CID_PREFIX}momentum-{today}-")}
    if done and not preview:
        print(f"  re-run: {len(done)} symbol(s) already ordered today -- "
              "not re-sized")
        orders = [o for o in orders if o[0] not in done]
    if preview:
        print(f"  PREVIEW ONLY (not a rebalance day): would place "
              f"{len(orders)} orders at equity ${equity:,.0f}")
        for s, side, q in orders:
            print(f"    {side.upper()} {q} {s} (~${q * latest[s]:,.0f})")
        return
    for s, side, q in [o for o in orders if o[1] == "sell"]:
        X.submit(b, state, "momentum", s, side, q, "12-1 rebalance: trim/drop",
                 today, dry_run)
    if not dry_run:
        X.settle(b, state)
    for s, side, q in [o for o in orders if o[1] == "buy"]:
        X.submit(b, state, "momentum", s, side, q,
                 f"12-1 top-decile ({prep['scores'][s]:+.1%})", today, dry_run)
    # equal-weight eligible benchmark: close out old members, reset to new
    ew = state["bench"].get("ew")
    level = _ew_level(ew, latest.to_dict()) if ew else 1.0
    state["bench"]["ew"] = {"formation": today, "level0": level,
                            "px0": {s: float(latest[s]) for s in eligible},
                            "last": {s: float(latest[s]) for s in eligible}}
    state["momentum"] = {"formation": today, "top": top,
                         "n_eligible": len(eligible),
                         "scores": {s: float(prep["scores"][s]) for s in top}}


def _ew_level(ew: dict, prices: dict) -> float:
    last = ew["last"]
    for s in last:
        if s in prices:
            last[s] = float(prices[s])
    rel = [last[s] / ew["px0"][s] for s in ew["px0"]]
    return ew["level0"] * sum(rel) / len(rel)


def btc_sleeve(b, state, today_utc: str, dry_run: bool):
    now = _utcnow()
    px = market.btc_price_now(b)
    then_ts = now - timedelta(days=S.BTC_LOOKBACK_DAYS)
    px_then, bar_t = market.btc_price_at(b, then_ts)
    on = sig.btc_signal(px, px_then)
    held = state["sleeves"]["btc"]["positions"].get(S.BTC_SYMBOL, 0.0)
    print(f"BTC trend: now {px:,.2f} vs {S.BTC_LOOKBACK_DAYS}d ago "
          f"{px_then:,.2f} (bar {bar_t}) "
          f"-> {'LONG' if on else 'CASH'}; sleeve holds {held}")
    o = sig.trend_order(on, held, b.equity(), S.ALLOC["btc"], px, True,
                        decimals=6)
    # second-source check on both prices that set the signal
    st_now, d_now = sig.price_crosscheck(px, market.btc_reference_now())
    st_then, d_then = sig.price_crosscheck(px_then,
                                           market.btc_reference_at(then_ts))
    xdetail = f"now: {d_now}; {S.BTC_LOOKBACK_DAYS}d ago: {d_then}"
    print(f"  price check now={st_now} then={st_then} -- {xdetail}")
    if o is None:
        print("  no trade (signal unchanged)")
        return f"signal {'LONG' if on else 'CASH'}, no trade; {xdetail}"
    if "mismatch" in (st_now, st_then):
        print("  NOT TRADING: Alpaca price disagrees with the reference "
              f"by more than {S.BTC_XCHECK_TOL:.0%}")
        return f"skip_price_mismatch; {xdetail}"
    side, qty = o
    X.submit(b, state, "btc", S.BTC_SYMBOL, side, qty,
             f"BTC {px:,.0f} {'>' if on else '<='} {S.BTC_LOOKBACK_DAYS}d-ago "
             f"{px_then:,.0f}",
             today_utc, dry_run, asset="crypto")
    unv = " (UNVERIFIED price)" if "unverified" in (st_now, st_then) else ""
    return f"ordered {side} {qty}{unv}; {xdetail}"


# -- equity log ----------------------------------------------------------------

def log_equity(b, state, today: str, dry_run: bool):
    if ledger.equity_logged(today):
        print(f"daily_equity: row for {today} already logged (append-only)")
        return
    syms = set(S.BENCH_SYMBOLS)
    for sl in ("qqq", "momentum"):
        syms |= set(state["sleeves"][sl]["positions"])
    ew = state["bench"].get("ew")
    if ew:
        syms |= set(ew["px0"])
    prices = market.latest_prices(b, sorted(syms))
    prices[S.BTC_SYMBOL] = market.btc_price_now(b)
    missing = [s for sl in ledger.LEDGER_SLEEVES
               for s in state["sleeves"][sl]["positions"] if s not in prices]
    if missing:
        raise RuntimeError(f"no price for held {missing}; equity row skipped")
    total = b.equity()
    vals = {sl: ledger.sleeve_value(state, sl, prices)
            for sl in ledger.LEDGER_SLEEVES}
    start = state["bench"].setdefault("start", {
        "date": today, "QQQ": prices["QQQ"], "SPY": prices["SPY"],
        "BTC/USD": prices[S.BTC_SYMBOL]})
    row = {"date": today,
           "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "total_equity": round(total, 2),
           **{k: round(v, 2) for k, v in vals.items()},
           "wheel": round(total - sum(vals.values()), 2),
           "qqq_px": prices["QQQ"], "spy_px": prices["SPY"],
           "btc_px": prices[S.BTC_SYMBOL],
           "bench_qqq": round(prices["QQQ"] / start["QQQ"], 6),
           "bench_spy": round(prices["SPY"] / start["SPY"], 6),
           # wheel benchmark (owner 2026-11-29): SPY buy-and-hold, $ scaled
           # to the 15% sleeve at inception
           "bench_wheel_spy": round(state["inception"]["equity"]
                                    * S.ALLOC["wheel"]
                                    * prices["SPY"] / start["SPY"], 2),
           "bench_btc": round(prices[S.BTC_SYMBOL] / start["BTC/USD"], 6),
           "bench_ew_eligible": round(_ew_level(ew, prices), 6) if ew else "",
           "ew_members": len(ew["px0"]) if ew else ""}
    print("daily_equity:", {k: row[k] for k in
                            ("total_equity", "qqq", "momentum", "btc", "wheel")})
    if not dry_run:
        ledger.append_equity(row)


# -- commands ------------------------------------------------------------------

def cmd_stocks(a):
    if a.dry_run:
        _dry_sandbox()
    b = _connect()
    state = ledger.load()
    _prepare(b, state, a.dry_run)
    now = market.now_et()
    today = now.date()
    cal = _trading_days(b, today)
    days = [date.fromisoformat(c["date"]) for c in cal]
    if today not in days:
        print(f"{today}: not a trading day -- nothing to do")
        W.log_run("stocks", now, "not_trading_day", "", a.dry_run)
        return
    month_end = sig.is_last_trading_day(days, today)
    tdate = today.isoformat()
    chk = state["checks"]
    pending = {"qqq": chk.get("qqq") != tdate,
               "wheel": chk.get("wheel") != tdate,
               "momentum": month_end
               and chk.get("momentum") != today.strftime("%Y-%m")}
    if not any(pending.values()) and not a.dry_run:
        print(f"{today}: stocks already checked today -- idempotent exit")
        W.log_run("stocks", now, "idempotent", "already checked today")
        log_equity(b, state, tdate, a.dry_run)
        ledger.save(state)
        return
    check_t = now.replace(hour=S.STOCK_CHECK_ET[0], minute=S.STOCK_CHECK_ET[1],
                          second=0, microsecond=0)
    if not a.dry_run:
        win = W.stock_window(now)
        todo = ",".join(k for k, v in pending.items() if v)
        if win == "skip_early":
            W.log_run("stocks", now, "skip_early",
                      f"started {now:%H:%M} ET, before the "
                      f"{S.STOCK_WINDOW_EARLIEST_ET[0]:02d}:"
                      f"{S.STOCK_WINDOW_EARLIEST_ET[1]:02d} window; "
                      f"pending {todo}")
            return
        if win == "skip_late":
            W.log_run("stocks", now, "skip_late",
                      f"started {now:%H:%M} ET, after "
                      f"{S.STOCK_WINDOW_LATEST_ET[0]:02d}:"
                      f"{S.STOCK_WINDOW_LATEST_ET[1]:02d}; NOT trading "
                      f"today; pending {todo}")
            log_equity(b, state, today.isoformat(), a.dry_run)
            ledger.save(state)
            return
        missed = W.missed_days(days, chk.get("qqq"), today,
                               (state["inception"] or {}).get("date"))
        if missed:
            W.log_run("stocks", now, "missed_days",
                      " ".join(d.isoformat() for d in missed))
    do_mom = pending["momentum"] or a.preview_momentum
    prep = momentum_prepare(b, today) if do_mom else None
    if not a.dry_run:
        _sleep_until(check_t)
        if not market.clock(b)["is_open"]:
            print("Market closed at 15:50 ET (early close) -- no stock check "
                  "today")
            W.log_run("stocks", market.now_et(), "early_close", "")
            log_equity(b, state, today.isoformat(), a.dry_run)
            ledger.save(state)
            return
    print(f"=== stocks run {market.now_et():%Y-%m-%d %H:%M} ET"
          f"{' (DRY RUN)' if a.dry_run else ''} ===")

    def mark(component, value):
        # Mark BEFORE trading: a crash-and-rerun can never check twice.
        if not a.dry_run:
            chk[component] = value
            ledger.save(state)

    if pending["qqq"] or a.dry_run:
        mark("qqq", tdate)
        qqq_sleeve(b, state, tdate, a.dry_run)
    if prep is not None:
        momentum_sleeve(b, state, prep, tdate, a.dry_run,
                        preview=not month_end)
        if month_end:
            mark("momentum", today.strftime("%Y-%m"))
    else:
        nxt = next(d for d in days if d >= today
                   and sig.is_last_trading_day(days, d))
        print(f"Momentum: not a rebalance day (next: {nxt})")
    if pending["wheel"] or a.dry_run:
        mark("wheel", tdate)
        print("Wheel (existing wheel_bot, unchanged):")
        for oid in wheel_sleeve.run(a.dry_run):
            X.track_external(state, "wheel", b.get_order(oid),
                             "wheel_bot order")
    W.log_run("stocks", market.now_et(), "checked",
              ",".join(k for k, v in pending.items() if v) or "dry-run",
              a.dry_run)
    if not a.dry_run:
        ledger.save(state)
        for o in X.settle(b, state):
            print(f"  STILL OPEN after {S.FILL_TIMEOUT_S}s: {o['cid']} "
                  f"({o['status']}) -- next run settles it")
    log_equity(b, state, tdate, a.dry_run)
    ledger.save(state)


def cmd_btc(a):
    if a.dry_run:
        _dry_sandbox()
    b = _connect()
    state = ledger.load()
    _prepare(b, state, a.dry_run)
    now = _utcnow()
    today = now.date().isoformat()
    if state["checks"].get("btc") == today and not a.dry_run:
        print(f"{today} UTC: BTC already checked today -- idempotent exit")
        W.log_run("btc", now, "idempotent", "already checked today")
        return
    win = W.btc_window(now)
    if win != "now" and not a.dry_run:
        W.log_run("btc", now, win,
                  f"started {now:%H:%M} UTC, outside "
                  f"{S.BTC_CHECK_UTC[0]:02d}:{S.BTC_CHECK_UTC[1]:02d}-"
                  f"{S.BTC_WINDOW_LATEST_UTC[0]:02d}:"
                  f"{S.BTC_WINDOW_LATEST_UTC[1]:02d} UTC; NOT trading")
        return
    print(f"=== btc run {now:%Y-%m-%d %H:%M} UTC"
          f"{' (DRY RUN)' if a.dry_run else ''} ===")
    if not a.dry_run:                 # mark BEFORE trading (see cmd_stocks)
        state["checks"]["btc"] = today
        ledger.save(state)
    detail = btc_sleeve(b, state, today, a.dry_run)
    if not a.dry_run:
        X.settle(b, state)
    ledger.save(state)
    action = "skip_price_mismatch" if detail.startswith("skip_") \
        else "checked"
    W.log_run("btc", now, action, detail, a.dry_run)


def cmd_status(a):
    b = _connect()
    state = ledger.load()
    inc = state["inception"]
    print(f"Inception: {inc}")
    eq = b.equity()
    print(f"Account equity now: ${eq:,.2f}"
          + (f"  ({eq / inc['equity'] - 1:+.2%} since inception)" if inc else ""))
    for sl in ledger.LEDGER_SLEEVES:
        print(f"  {sl:<9} positions {state['sleeves'][sl]['positions'] or '-'}"
              f"  net cash {state['sleeves'][sl]['net_cash']:+,.2f}")
    print(f"  checks: {state['checks']}")
    p = ledger.equity_path()
    if os.path.exists(p):
        rows = list(csv.DictReader(open(p)))
        print(f"Last daily_equity rows ({len(rows)} total):")
        for r in rows[-5:]:
            print("  ", {k: r[k] for k in ("date", "total_equity", "qqq",
                                           "momentum", "btc", "wheel")})
    for sym, p_ in b.all_positions().items():
        print(f"  broker position {sym}: {p_['qty']} @ {p_['avg_entry_price']}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("stocks")
    ps.add_argument("--dry-run", action="store_true")
    ps.add_argument("--preview-momentum", action="store_true",
                    help="dry-run aid: rank + print momentum orders even when "
                         "today is not the rebalance day (never trades them)")
    pb = sub.add_parser("btc")
    pb.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    a = p.parse_args(argv)
    if getattr(a, "preview_momentum", False) and not a.dry_run:
        sys.exit("--preview-momentum is only allowed with --dry-run")
    {"stocks": cmd_stocks, "btc": cmd_btc, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()

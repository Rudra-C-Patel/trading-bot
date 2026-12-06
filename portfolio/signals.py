"""Pure signal + sizing logic for the paper portfolio. No network, no broker.

Definitions mirror research/2026-11-24/sweep.py and momentum_broad.py:
  * QQQ:  long when close > SMA200, where SMA200 includes today's close
          (sweep.py: c > c.rolling(200).mean()). Live, "today's close" is
          the 15:50 ET latest price.
  * 12-1: score = P(last close of month M-1) / P(last close of month M-12) - 1
          at formation month M (sweep.py: me.shift(1)/me.shift(12)-1 read at
          the formation month-end). Eligible = price > $5 and 50-day average
          dollar volume > $50M at formation, with a valid score. Top decile =
          len(eligible) // 10, capped at 30 names (plan), equal weight.
  * BTC:  long when price now > price 252 days ago (PAPER_PLAN_2026-11.md,
          pre-registered correction 2026-11-29 to match sweep.py shift(252)).
"""
from __future__ import annotations

import math
from datetime import date

import pandas as pd

from . import settings as S


# -- 1. QQQ trend ------------------------------------------------------------

def qqq_signal(completed_closes: pd.Series, latest_price: float,
               n: int = S.QQQ_SMA_DAYS) -> tuple[bool, float]:
    """(long?, sma). `completed_closes` = prior sessions' closes (today
    excluded); the latest price stands in for today's close."""
    hist = completed_closes.dropna()
    if len(hist) < n - 1 or not (latest_price and latest_price > 0):
        raise ValueError(f"need {n - 1} completed closes + a latest price, "
                         f"got {len(hist)}")
    window = list(hist.iloc[-(n - 1):]) + [float(latest_price)]
    sma = sum(window) / n
    return latest_price > sma, sma


# -- 2. US 12-1 momentum -------------------------------------------------------

def month_end_closes(closes: pd.DataFrame) -> pd.DataFrame:
    """Last available close of each calendar month (rows = month periods)."""
    c = closes.copy()
    c.index = pd.DatetimeIndex(c.index)
    return c.groupby(c.index.to_period("M")).last()


def momentum_12_1(closes: pd.DataFrame, asof: date) -> pd.Series:
    """12-1 score per symbol for formation month = month of `asof`.
    `closes` = completed daily closes (any trailing partial month is fine:
    only months M-1 and M-12 are read). NaN where history is missing."""
    me = month_end_closes(closes)
    m = pd.Period(asof, "M")
    p1, p12 = m - 1, m - 12
    if p1 not in me.index or p12 not in me.index:
        raise ValueError(f"need month-end closes for {p12} and {p1}")
    return me.loc[p1] / me.loc[p12] - 1


def momentum_select(scores: pd.Series, latest: pd.Series,
                    dollar_vol: pd.Series) -> tuple[list[str], list[str]]:
    """(top names, eligible names). Eligible = price > $5, 50d $vol > $50M,
    valid score. Top = len(eligible)//10 best scores, capped at 30."""
    df = pd.DataFrame({"score": scores, "px": latest, "dv": dollar_vol})
    el = df[(df.px > S.MOM_MIN_PRICE) & (df.dv > S.MOM_MIN_DOLLAR_VOL)]
    el = el[el.score.notna() & el.score.apply(math.isfinite)]
    n = min(len(el) // S.MOM_TOP_FRACTION, S.MOM_MAX_NAMES)
    top = el.score.sort_values(ascending=False, kind="mergesort")
    return list(top.index[:n]), sorted(el.index)


# -- 3. BTC trend ------------------------------------------------------------

def btc_signal(price_now: float, price_then: float) -> bool:
    if not (price_now and price_now > 0 and price_then and price_then > 0):
        raise ValueError("need positive prices now and at the lookback")
    return price_now > price_then


# -- calendar ------------------------------------------------------------------

def is_last_trading_day(trading_days: list[date], d: date) -> bool:
    """True iff `d` is a trading day and no later trading day in the list
    falls in the same month. `trading_days` must extend past month-end."""
    if d not in trading_days:
        return False
    if not any((x.year, x.month) > (d.year, d.month) for x in trading_days):
        raise ValueError("calendar must extend beyond the month of d")
    return not any(x > d and (x.year, x.month) == (d.year, d.month)
                   for x in trading_days)


# -- sizing (fraction of ACCOUNT equity) ---------------------------------------

def floor_qty(qty: float, fractionable: bool, decimals: int = 4) -> float:
    if qty <= 0:
        return 0.0
    if not fractionable:
        return float(math.floor(qty))
    f = 10 ** decimals
    return math.floor(qty * f + 1e-9) / f


def target_qty(equity: float, weight: float, price: float,
               fractionable: bool, decimals: int = 4) -> float:
    """Quantity worth `weight` x account equity at `price`, floored."""
    if equity <= 0 or price <= 0 or weight <= 0:
        return 0.0
    return floor_qty(equity * weight / price, fractionable, decimals)


def trend_order(long_signal: bool, held_qty: float, equity: float,
                weight: float, price: float, fractionable: bool,
                decimals: int = 4) -> tuple[str, float] | None:
    """Trade only when the signal disagrees with the sleeve's holding.
    Returns (side, qty) or None."""
    if long_signal and held_qty <= 0:
        q = target_qty(equity, weight, price, fractionable, decimals)
        return ("buy", q) if q > 0 else None
    if not long_signal and held_qty > 0:
        return ("sell", held_qty)
    return None


def momentum_orders(held: dict[str, float], top: list[str], equity: float,
                    prices: dict[str, float],
                    fractionable: dict[str, bool]) -> list[tuple[str, str, float]]:
    """Equal-weight top names at ALLOC['momentum'] x equity; sell dropouts.
    Returns [(symbol, side, qty)], all sells before any buy."""
    targets: dict[str, float] = {}
    if top:
        w = S.ALLOC["momentum"] / len(top)
        for s in top:
            targets[s] = target_qty(equity, w, prices[s],
                                    fractionable.get(s, False))
    sells, buys = [], []
    for s in sorted(set(held) | set(targets)):
        cur, tgt = held.get(s, 0.0), targets.get(s, 0.0)
        if s not in targets:                      # dropped out: sell all
            if cur > 0:
                sells.append((s, "sell", cur))
            continue
        d = round(tgt - cur, 6)
        if d > 0:
            buys.append((s, "buy", floor_qty(d, fractionable.get(s, False))))
        elif d < 0:
            sells.append((s, "sell",
                          floor_qty(-d, fractionable.get(s, False))))
    return [o for o in sells + buys if o[2] > 0]


# -- data integrity -----------------------------------------------------------

def price_crosscheck(primary: float, refs: dict[str, float],
                     tol: float = S.BTC_XCHECK_TOL) -> tuple[str, str]:
    """('ok' | 'mismatch' | 'unverified', detail). Compares the primary
    price with the median of the reference prices."""
    vals = sorted(v for v in refs.values() if v and v > 0)
    if not vals:
        return "unverified", "no reference price reachable"
    mid = len(vals) // 2
    med = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    dev = primary / med - 1
    detail = (f"alpaca {primary:,.2f} vs ref median {med:,.2f} "
              f"({dev:+.2%}; " + ", ".join(f"{k} {v:,.2f}"
                                           for k, v in sorted(refs.items()))
              + ")")
    return ("ok" if abs(dev) <= tol else "mismatch"), detail

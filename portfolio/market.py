"""Market data for the paper portfolio, over the guarded AlpacaBroker session.

Stocks: SIP daily bars (free plan: request end >= 15 min ago), adjustment=all;
latest prices from the free real-time IEX snapshot. Crypto: Alpaca crypto
data (free, real-time). Never prints credentials or the account number.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from alpaca_broker import DATA_URL

from . import settings as S

ET = ZoneInfo("America/New_York")
CHUNK = 100


def now_et() -> datetime:
    return datetime.now(ET)


def _sip_end() -> str:
    return (datetime.now(timezone.utc)
            - timedelta(minutes=S.SIP_DELAY_MIN)).isoformat()


def daily_bars(b, symbols: list[str], start: date) -> dict[str, pd.DataFrame]:
    """Completed daily SIP bars (today's partial bar dropped):
    symbol -> DataFrame[close, volume] indexed by session date."""
    today = now_et().date()
    rows: dict[str, list] = {}
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i:i + CHUNK]
        params = dict(symbols=",".join(chunk), timeframe="1Day",
                      start=start.isoformat(), end=_sip_end(), feed="sip",
                      adjustment="all", limit=10000)
        while True:
            data = b._get(DATA_URL + "/v2/stocks/bars", **params)
            for sym, bars in (data.get("bars") or {}).items():
                rows.setdefault(sym, []).extend(bars)
            tok = data.get("next_page_token")
            if not tok:
                break
            params["page_token"] = tok
    out = {}
    for sym, bars in rows.items():
        df = pd.DataFrame(bars)
        df["d"] = pd.to_datetime(df["t"].str[:10])
        df = df[df["d"].dt.date < today]
        if len(df):
            out[sym] = (df.set_index("d")[["c", "v"]]
                        .rename(columns={"c": "close", "v": "volume"})
                        .sort_index())
    return out


def latest_prices(b, symbols: list[str]) -> dict[str, float]:
    """Latest real-time IEX trade price (fallback: IEX quote mid)."""
    out = {}
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i:i + CHUNK]
        snaps = b._get(DATA_URL + "/v2/stocks/snapshots",
                       symbols=",".join(chunk), feed="iex")
        for sym, s in (snaps or {}).items():
            if not s:
                continue
            px = (s.get("latestTrade") or {}).get("p")
            if not px:
                q = s.get("latestQuote") or {}
                if q.get("bp") and q.get("ap"):
                    px = (q["bp"] + q["ap"]) / 2
            if px and px > 0:
                out[sym] = float(px)
    return out


def btc_price_now(b) -> float:
    d = b._get(DATA_URL + "/v1beta3/crypto/us/latest/trades",
               symbols=S.BTC_SYMBOL)
    return float(d["trades"][S.BTC_SYMBOL]["p"])


def btc_price_at(b, ts: datetime) -> tuple[float, str]:
    """Close of the last 1-minute BTC/USD bar at or before `ts` (searching
    back up to 6 hours). Returns (price, bar timestamp)."""
    d = b._get(DATA_URL + "/v1beta3/crypto/us/bars", symbols=S.BTC_SYMBOL,
               timeframe="1Min", start=(ts - timedelta(hours=6)).isoformat(),
               end=ts.isoformat(), limit=10000, sort="desc")
    bars = (d.get("bars") or {}).get(S.BTC_SYMBOL) or []
    if not bars:
        raise RuntimeError(f"no BTC/USD bars in the 6h before {ts}")
    last = max(bars, key=lambda x: x["t"])
    return float(last["c"]), last["t"]


def calendar(b, start: date, end: date) -> list[dict]:
    return b._get(b.base + "/v2/calendar", start=start.isoformat(),
                  end=end.isoformat())


def clock(b) -> dict:
    return b._get(b.base + "/v2/clock")


def us_equity_assets(b) -> dict[str, dict]:
    """symbol -> {tradable, fractionable} for active US equities."""
    return {a["symbol"]: {"tradable": a["tradable"],
                          "fractionable": a["fractionable"]}
            for a in b._get(b.base + "/v2/assets", status="active",
                            asset_class="us_equity")}


def momentum_universe(assets: dict[str, dict]) -> list[str]:
    """US common stocks -- the same NASDAQ Trader directory filter the
    research universe used (scanner._fetch_broad_tickers), mapped from Yahoo
    class-share form (BRK-B) to Alpaca form (BRK.B), restricted to tradable
    Alpaca assets."""
    import scanner
    out = []
    for t in scanner._fetch_broad_tickers():
        sym = t.replace("-", ".")
        if assets.get(sym, {}).get("tradable"):
            out.append(sym)
    return sorted(out)


# -- second-source BTC prices (public, unauthenticated, read-only) -----------

COINBASE = "https://api.exchange.coinbase.com/products/BTC-USD"
KRAKEN = "https://api.kraken.com/0/public/Ticker?pair=XBTUSD"
_UA = {"User-Agent": "paper-portfolio-price-check"}


def _get_json(url: str, timeout: float = 10.0):
    import json
    import urllib.request
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def btc_reference_now(fetch=_get_json) -> dict[str, float]:
    """Spot BTC/USD from Coinbase and Kraken. Sources that fail are left
    out (the caller decides what an empty result means)."""
    out = {}
    try:
        out["coinbase"] = float(fetch(COINBASE + "/ticker")["price"])
    except Exception as e:                      # noqa: BLE001
        print(f"  price check: coinbase unavailable ({type(e).__name__})")
    try:
        r = fetch(KRAKEN)["result"]
        out["kraken"] = float(next(iter(r.values()))["c"][0])
    except Exception as e:                      # noqa: BLE001
        print(f"  price check: kraken unavailable ({type(e).__name__})")
    return out


def btc_reference_at(ts: datetime, fetch=_get_json) -> dict[str, float]:
    """Close of the last Coinbase 1-minute candle at or before `ts`
    (searching back 30 min). Empty dict when unavailable."""
    start = (ts - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        rows = fetch(f"{COINBASE}/candles?granularity=60&start={start}"
                     f"&end={end}")
        cutoff = ts.timestamp()
        rows = [r for r in rows if r[0] <= cutoff]
        if rows:
            return {"coinbase": float(max(rows, key=lambda r: r[0])[4])}
    except Exception as e:                      # noqa: BLE001
        print(f"  price check: coinbase candles unavailable "
              f"({type(e).__name__})")
    return {}

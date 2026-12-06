"""Apply the research gate (research/gate.py: 1,000 bar permutations,
p < 0.01, AND Deflated Sharpe > 0.95) to the 8 survivors of the
2026-11-24 sweep (research/2026-11-24/sweep.py, sweep_results.csv).

The strategy code below re-implements the sweep's survivor rules exactly
(same data files, costs, position lag); `sharpe_sweep` in the output must
match the sweep's Sharpe column, which is checked before anything else.

    .venv/bin/python research/2026-12-05/gate_survivors.py [--n 1000]

Writes research/2026-12-05/gate_results.csv. Deterministic (seed 20261205).
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "research"))
import gate as G                                        # noqa: E402

DATA = os.path.join(ROOT, "data")
SWEEP = os.path.join(ROOT, "research", "2026-11-24", "sweep_results.csv")
SEED = 20261205


# -- data (as sweep.py) ----------------------------------------------------------

def _daily(b):
    g = b.groupby(b.index.date)
    d = pd.DataFrame({"Open": g.Open.first(), "High": g.High.max(),
                      "Low": g.Low.min(), "Close": g.Close.last()})
    d.index = pd.to_datetime(d.index)
    return d


def load_daily(sym):
    if sym == "BTC":
        b = pd.read_pickle(os.path.join(
            DATA, "suite_bars_BTCUSD_1Hour_2021-01-01_2026-07-12.pkl"))
        return b.resample("D").agg({"Open": "first", "High": "max",
                                    "Low": "min", "Close": "last"}).dropna()
    b = pd.read_pickle(os.path.join(
        DATA, f"suite_bars_{sym}_15Min_2016-01-01_2026-07-12.pkl"))
    return _daily(b)


# -- timing survivors (sweep.py timing()) -------------------------------------

def timing_rule(name, cost):
    def run(df):
        c = df["Close"]
        r = c.pct_change()
        sma = lambda n: c.rolling(n).mean()            # noqa: E731
        pos = {"SMA200 long/flat": c > sma(200),
               "SMA50>SMA200 long/flat": sma(50) > sma(200),
               "12m time-series momentum long/flat": c / c.shift(252) > 1,
               }[name]
        pos = pos.astype(float).shift(1).fillna(0)
        return (pos * r - pos.diff().abs().fillna(0) * cost).dropna()
    return run


# -- cross-sectional survivors (sweep.py, US stocks monthly) -------------------

class XSection:
    """12-1 / 6-1 momentum, top decile of names with price > $5 and 50d
    $vol > $50M, 10 bp per unit turnover -- as sweep.py. Signals are built
    from monthly returns so that a row permutation of the returns panel
    gives a consistent synthetic history. Eligibility (a universe filter
    on price level and dollar volume) stays on the real dates."""

    def __init__(self):
        d = pd.read_pickle(os.path.join(
            DATA, "prices_2020-01-01_2024-12-31_5321.pkl"))
        C = pd.DataFrame({k: v["Close"] for k, v in d.items() if len(v)}) \
            .sort_index()
        V = pd.DataFrame({k: v["Volume"] for k, v in d.items() if len(v)}) \
            .sort_index()
        dv = (C * V).rolling(50).mean().resample("ME").last()
        me = C.resample("ME").last()
        self.raw = me.pct_change(fill_method=None)       # signal input
        self.el = ((me > 5) & (dv > 50e6)).to_numpy()
        self.index = me.index

    def run(self, raw: pd.DataFrame, lookback: int) -> pd.Series:
        # sweep: signal at row i-1 = me[i-2]/me[i-1-lookback] - 1
        #      = prod(1 + raw[j]) for j in (i-lookback, i-2], next ret raw[i]
        lr = np.log1p(raw.clip(lower=-0.999999))
        sig = np.expm1(lr.rolling(lookback - 1).sum().shift(1)).to_numpy()
        nxt = raw.clip(-0.95, 3).to_numpy()
        out, prev = [], set()
        for i in range(13, len(raw)):
            s = sig[i - 1]
            ok = self.el[i - 1] & np.isfinite(s)
            idx = np.flatnonzero(ok)
            k = len(idx) // 10
            if k == 0:
                out.append(np.nan)
                continue
            # nlargest with a stable tie-break on column order, as pandas
            top_i = idx[np.argsort(-s[idx], kind="stable")[:k]]
            top = set(top_i.tolist())
            to = len(top ^ prev) / max(len(top), 1)
            prev = top
            out.append(np.nanmean(nxt[i, top_i]) - to * 0.001)
        return pd.Series(out, index=self.index[13:]).dropna()

    def perm_test(self, lookback, n, seed):
        real = G.sharpe(self.run(self.raw, lookback), 12)
        rng = np.random.default_rng(seed)
        perm = np.array([G.sharpe(self.run(
            G.permute_panel_rows(self.raw, rng, start=1), lookback), 12)
            for _ in range(n)])
        k = int((perm >= real - 1e-9).sum())
        return {"sharpe": real, "p": (1 + k) / (1 + n), "n": n,
                "perm_mean": float(perm.mean()),
                "perm_p95": float(np.quantile(perm, 0.95))}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=G.PERM_N)
    a = ap.parse_args(argv)
    sw = pd.read_csv(SWEEP)
    trials_all = sw["Sharpe"].to_numpy(float)
    # One trial is degenerate: "BTC daily / Overnight hold (close->open)"
    # (Sharpe -34; BTC trades 24/7, so close->open is a ~1-minute hold paying
    # 2 x 10 bp a day). It alone inflates the trial-Sharpe std from ~0.45 to
    # 5.0 and drives every DSR to 0. The gate uses the dispersion WITHOUT it
    # (it is still counted in n_trials); DSR with it is reported too.
    degenerate = np.abs(trials_all) > 10
    trials = trials_all[~degenerate]
    n_trials = len(trials_all)
    surv = sw[sw.SURVIVOR]
    rows = []
    xs = None
    for _, s in surv.iterrows():
        t0 = time.time()
        area, name = s["area"], s["strategy"]
        if area.startswith("US stocks"):
            xs = xs or XSection()
            lb = {"12-1 momentum": 12, "6-1 momentum": 6}[name]
            rets = xs.run(xs.raw, lb)
            per = 12
            pt = xs.perm_test(lb, a.n, SEED)
        else:
            sym = area.split()[0]
            per = 365 if sym == "BTC" else 252
            cost = {"SPY": 0.0001, "QQQ": 0.0001, "BTC": 0.001}[sym]
            df = load_daily(sym)[["Close"]]
            rule = timing_rule(name, cost)
            rets = rule(df)
            pt = G.permutation_test(df, rule, per, n=a.n, seed=SEED)
        ds = G.deflated_sharpe(rets, per, trials, n_trials)
        ds_all = G.deflated_sharpe(rets, per, trials_all, n_trials)
        row = {"area": area, "strategy": name,
               "sharpe_sweep": round(float(s["Sharpe"]), 4),
               "sharpe_here": round(pt["sharpe"], 4),
               "perm_n": pt["n"], "perm_p": round(pt["p"], 4),
               "perm_mean_sharpe": round(pt["perm_mean"], 3),
               "perm_p95_sharpe": round(pt["perm_p95"], 3),
               "dsr": round(ds["dsr"], 4),
               "sr0_annual": round(ds["sr0_annual"], 3),
               "dsr_incl_degenerate": round(ds_all["dsr"], 4),
               "n_trials": ds["n_trials"], "T": len(rets),
               "perm_pass": pt["p"] < G.PERM_ALPHA,
               "dsr_pass": ds["dsr"] > G.DSR_MIN,
               "GATE": G.gate(pt["p"], ds["dsr"])}
        if not math.isclose(row["sharpe_here"], row["sharpe_sweep"],
                            abs_tol=0.02):
            raise SystemExit(f"{area} / {name}: re-implementation Sharpe "
                             f"{row['sharpe_here']} != sweep "
                             f"{row['sharpe_sweep']} -- fix before gating")
        rows.append(row)
        print(f"{area:<42} {name:<36} Sh {row['sharpe_here']:5.2f}  "
              f"perm p {row['perm_p']:.4f} (null mean {row['perm_mean_sharpe']:.2f}, "
              f"95% {row['perm_p95_sharpe']:.2f})  DSR {row['dsr']:.3f} "
              f"(SR0 {row['sr0_annual']:.2f})  "
              f"-> {'PASS' if row['GATE'] else 'FAIL'}  "
              f"[{time.time() - t0:.0f}s]", flush=True)
    out = pd.DataFrame(rows)
    if a.n == G.PERM_N:
        out.to_csv(os.path.join(HERE, "gate_results.csv"), index=False)
    return out


if __name__ == "__main__":
    main()

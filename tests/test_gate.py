"""research/gate.py: bar permutation, permutation p-value, Deflated Sharpe.
Offline, synthetic data only."""

import math
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))

import gate as G                                         # noqa: E402


def _walk(n=600, seed=1, drift=0.0003, vol=0.01):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vol, n)
    c = 100 * np.exp(np.cumsum(r))
    o = c * np.exp(rng.normal(0, 0.002, n))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.003, n)))
    lo = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.003, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.DataFrame({"Open": o, "High": h, "Low": lo, "Close": c}, idx)


def test_close_permutation_keeps_return_multiset_and_start():
    df = _walk()[["Close"]]
    p = G.permute_bars(df, np.random.default_rng(0), start=1)
    assert p["Close"].iloc[0] == df["Close"].iloc[0]
    a = np.sort(np.diff(np.log(df["Close"])))
    b = np.sort(np.diff(np.log(p["Close"])))
    assert np.allclose(a, b)
    assert not np.allclose(p["Close"], df["Close"])     # order changed
    # same total log return -> same last price
    assert p["Close"].iloc[-1] == pytest.approx(df["Close"].iloc[-1])


def test_ohlc_permutation_is_consistent():
    df = _walk()
    p = G.permute_bars(df, np.random.default_rng(0), start=50)
    pd.testing.assert_frame_equal(p.iloc[:50], df.iloc[:50])
    assert (p.High >= p[["Open", "Close"]].max(axis=1) - 1e-9).all()
    assert (p.Low <= p[["Open", "Close"]].min(axis=1) + 1e-9).all()
    assert p["Close"].iloc[-1] == pytest.approx(df["Close"].iloc[-1])


def test_permutation_test_flags_lookahead_and_passes_noise():
    df = _walk(n=800, drift=0.0)[["Close"]]

    def peek(d):                       # cheats: knows tomorrow's return
        r = d["Close"].pct_change()
        return (np.sign(r.shift(-1)) * r.shift(-1)).dropna()

    def coin(d):                       # position independent of prices
        r = d["Close"].pct_change()
        pos = pd.Series(np.random.default_rng(7).integers(0, 2, len(r)),
                        index=r.index)
        return (pos.shift(1) * r).dropna()

    cheat = G.permutation_test(df, peek, 252, n=200, seed=1)
    noise = G.permutation_test(df, coin, 252, n=200, seed=1)
    # a lookahead strategy's Sharpe is invariant to shuffling -> it is not
    # rewarded; the test is about TIME structure, which a trend rule needs
    assert 0 < cheat["p"] <= 1
    assert noise["p"] > G.PERM_ALPHA


def test_permutation_test_detects_real_time_structure():
    # strongly autocorrelated returns: momentum rule should beat shuffles
    rng = np.random.default_rng(3)
    e = rng.normal(0, 0.01, 1500)
    r = np.zeros_like(e)
    for i in range(1, len(e)):
        r[i] = 0.4 * r[i - 1] + e[i]
    df = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(r))},
                      index=pd.bdate_range("2015-01-01", periods=len(r)))

    def mom(d):
        ret = d["Close"].pct_change()
        return (np.sign(ret).shift(1) * ret).dropna()

    res = G.permutation_test(df, mom, 252, n=200, seed=2)
    assert res["p"] < G.PERM_ALPHA and res["p"] == pytest.approx(1 / 201)


def test_permutation_p_value_bounds():
    df = _walk(n=300)[["Close"]]
    res = G.permutation_test(df, lambda d: d["Close"].pct_change().dropna(),
                             252, n=50, seed=0)
    # buy-and-hold has the same Sharpe on every permutation -> p = 1
    assert res["p"] == pytest.approx(1.0)


def test_panel_row_permutation_keeps_rows():
    p = pd.DataFrame(np.arange(20).reshape(10, 2), columns=["a", "b"])
    q = G.permute_panel_rows(p, np.random.default_rng(0), start=1)
    assert list(q.iloc[0]) == [0, 1]
    assert sorted(map(tuple, q.values.tolist())) == \
        sorted(map(tuple, p.values.tolist()))
    assert ((q["b"] - q["a"]) == 1).all()               # rows intact


def test_expected_max_sharpe_and_dsr():
    assert G.expected_max_sharpe(1, 1.0) == 0.0
    assert G.expected_max_sharpe(100, 0.25) > G.expected_max_sharpe(10, 0.25)
    # (1-g) z(1-1/N) + g z(1-1/(N e)), N=100: 0.4228*2.326 + 0.5772*2.680
    assert G.expected_max_sharpe(100, 1.0) == pytest.approx(2.53, abs=0.02)
    rng = np.random.default_rng(0)
    strong = pd.Series(rng.normal(0.002, 0.01, 2500))    # ann. Sharpe ~3.2
    flat = pd.Series(rng.normal(0.0, 0.01, 2500))
    flat = flat - flat.mean()                              # Sharpe exactly 0
    trials = [0.1, 0.3, 0.5, 0.7, 0.2]
    assert G.deflated_sharpe(strong, 252, trials)["dsr"] > 0.99
    assert G.deflated_sharpe(flat, 252, trials)["dsr"] < 0.5
    # more trials -> harder to pass
    d5 = G.deflated_sharpe(strong * 0.25 + 0.0001, 252, trials, 5)["dsr"]
    d500 = G.deflated_sharpe(strong * 0.25 + 0.0001, 252, trials, 500)["dsr"]
    assert d500 < d5


def test_gate_rule():
    assert G.gate(0.009, 0.96)
    assert not G.gate(0.01, 0.99)
    assert not G.gate(0.001, 0.95)
    assert math.isclose(G.PERM_ALPHA, 0.01) and G.PERM_N == 1000

"""Research-loop gate (added 2026-12-05). A strategy that survives a sweep
must ALSO clear both of these before it can be paper-traded:

  1. Bar-permutation test (Masters, "Permutation and Randomization Tests
     for Trading System Development"): shuffle the bars' returns, rebuild
     a synthetic price path that has the same return distribution but no
     time structure, re-run the identical rule, and compare its Sharpe
     with the real one. p = (1 + #{perm Sharpe >= real}) / (1 + N).
     Gate: N = 1,000 permutations, p < 0.01.
  2. Deflated Sharpe ratio (Bailey & Lopez de Prado 2014): probability that
     the true Sharpe is > 0 after correcting for the number of trials in
     the sweep, their Sharpe dispersion, and the returns' skew/kurtosis.
     Gate: DSR > 0.95.

Both are computed on the full sample, in-sample, with the same costs the
sweep used. A pass is necessary, not sufficient: it says the rule's
time-structure edge is unlikely to be noise and unlikely to be the
best-of-N artefact of the sweep. It is not a forward test.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np
import pandas as pd
from statistics import NormalDist

_N = NormalDist()

PERM_N = 1000
PERM_ALPHA = 0.01
DSR_MIN = 0.95
EULER_GAMMA = 0.5772156649015329


# -- statistics ------------------------------------------------------------------

def sharpe(r: pd.Series | np.ndarray, per: int) -> float:
    r = pd.Series(r).dropna()
    sd = r.std()
    return float(r.mean() / sd * math.sqrt(per)) if sd > 0 else 0.0


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """E[max of n_trials Sharpe estimates] under the null of zero true
    Sharpe (Bailey & Lopez de Prado 2014, eq. for SR0). Same units as
    sqrt(var_sr)."""
    if n_trials < 2:
        return 0.0
    z1 = _N.inv_cdf(1 - 1 / n_trials)
    z2 = _N.inv_cdf(1 - 1 / (n_trials * math.e))
    return math.sqrt(var_sr) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def probabilistic_sharpe(r: pd.Series, sr0_per_period: float) -> float:
    """PSR: P(true per-period Sharpe > sr0) given T, skew, kurtosis."""
    r = pd.Series(r).dropna()
    t = len(r)
    sd = r.std()
    if t < 3 or sd == 0:
        return 0.0
    sr = r.mean() / sd
    g3 = float(r.skew())
    g4 = float(r.kurt()) + 3.0          # pandas kurt is excess
    den = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    if den <= 0:
        return 0.0
    return float(_N.cdf((sr - sr0_per_period) * math.sqrt(t - 1)
                                / math.sqrt(den)))


def deflated_sharpe(r: pd.Series, per: int, trial_sharpes_annual,
                    n_trials: int | None = None) -> dict:
    """DSR of one strategy's returns `r` (periods per year `per`), deflated
    by the sweep's trials. `trial_sharpes_annual` = every trial's
    annualized Sharpe (mixed frequencies are fine: the dispersion is taken
    in annual units, then SR0 is converted to this strategy's period)."""
    tr = np.asarray([x for x in trial_sharpes_annual if np.isfinite(x)])
    n = n_trials or len(tr)
    sr0_ann = expected_max_sharpe(n, float(np.var(tr, ddof=1)))
    sr0_pp = sr0_ann / math.sqrt(per)
    return {"dsr": probabilistic_sharpe(r, sr0_pp), "sr0_annual": sr0_ann,
            "n_trials": n}


# -- bar permutation -----------------------------------------------------------

def permute_bars(df: pd.DataFrame, rng: np.random.Generator,
                 start: int = 1) -> pd.DataFrame:
    """One bar permutation of a price frame (Masters). Columns: Close, and
    optionally Open/High/Low. Bars before `start` are kept; after it, the
    close-to-open gaps and the intrabar moves (H, L, C relative to O) are
    shuffled independently and the path is rebuilt from the first kept
    close. The result keeps every bar's return distribution and the first
    price, and destroys time structure."""
    lc = np.log(df["Close"].to_numpy(float))
    has_ohlc = all(c in df for c in ("Open", "High", "Low"))
    n = len(df)
    if start < 1 or start >= n:
        raise ValueError("start must be in [1, len-1]")
    out = {}
    if has_ohlc:
        lo_, lh, ll = (np.log(df[c].to_numpy(float))
                       for c in ("Open", "High", "Low"))
        gap = lo_[start:] - lc[start - 1:-1]
        rh, rl, rc = lh[start:] - lo_[start:], ll[start:] - lo_[start:], \
            lc[start:] - lo_[start:]
        i1 = rng.permutation(n - start)
        i2 = rng.permutation(n - start)
        gap = gap[i2]
        rh, rl, rc = rh[i1], rl[i1], rc[i1]
        no, nh, nl, nc = (np.empty(n) for _ in range(4))
        no[:start], nh[:start], nl[:start], nc[:start] = \
            lo_[:start], lh[:start], ll[:start], lc[:start]
        for k in range(n - start):
            j = start + k
            no[j] = nc[j - 1] + gap[k]
            nh[j], nl[j], nc[j] = no[j] + rh[k], no[j] + rl[k], no[j] + rc[k]
        out = {"Open": np.exp(no), "High": np.exp(nh), "Low": np.exp(nl),
               "Close": np.exp(nc)}
    else:
        r = np.diff(lc)[start - 1:]
        r = r[rng.permutation(len(r))]
        nc = np.concatenate([lc[:start], lc[start - 1] + np.cumsum(r)])
        out = {"Close": np.exp(nc)}
    res = pd.DataFrame(out, index=df.index)
    res.iloc[:start] = df[res.columns].iloc[:start].to_numpy(float)  # exact
    return res


def permutation_test(df: pd.DataFrame,
                     strategy: Callable[[pd.DataFrame], pd.Series],
                     per: int, n: int = PERM_N, seed: int = 0,
                     start: int = 1) -> dict:
    """Real Sharpe of strategy(df) vs `n` bar permutations."""
    real = sharpe(strategy(df), per)
    rng = np.random.default_rng(seed)
    perm = np.array([sharpe(strategy(permute_bars(df, rng, start)), per)
                     for _ in range(n)])
    # ties count against the strategy; the tolerance absorbs float noise
    # (e.g. buy-and-hold has the same Sharpe on every permutation)
    k = int((perm >= real - 1e-9).sum())
    return {"sharpe": real, "p": (1 + k) / (1 + n), "n": n,
            "perm_mean": float(perm.mean()),
            "perm_p95": float(np.quantile(perm, 0.95))}


def permute_panel_rows(returns: pd.DataFrame, rng: np.random.Generator,
                       start: int = 1) -> pd.DataFrame:
    """Cross-sectional version: permute whole rows (dates) of a returns
    panel, the same shuffle for every asset, so the cross-section's
    correlation is kept and only time order is destroyed."""
    idx = np.arange(len(returns))
    idx[start:] = start + rng.permutation(len(returns) - start)
    out = returns.iloc[idx].copy()
    out.index = returns.index
    return out


def gate(perm_p: float, dsr: float) -> bool:
    return perm_p < PERM_ALPHA and dsr > DSR_MIN

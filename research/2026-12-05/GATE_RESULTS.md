# Research gate on the 2026-11-24 survivors (run 2026-12-05)

## The gate (added to `research/gate.py`, new standing rule)

A sweep survivor must also pass **both** of these tests before it can be paper-traded:

1. **Bar-permutation test, 1,000 permutations, p < 0.01** (Masters).
   - Shuffle the bars' returns: daily bars for the timing rules, whole monthly rows across all stocks for the cross-sectional rules.
   - Rebuild the price path, re-run the identical rule with the same costs, and compare Sharpe ratios.
   - p = (1 + #{perm ≥ real}) / 1,001.
2. **Deflated Sharpe ratio > 0.95** (Bailey & López de Prado).
   - n_trials = 47, the full sweep.
   - The trial-Sharpe dispersion excludes one degenerate trial: *BTC overnight hold*, Sharpe −34. BTC trades 24/7, so that trial is a 1-minute hold that pays 20 bp a day.
   - With that trial included, every DSR is 0.000 (column `dsr_incl_degenerate`).

Before gating, the script checks that its re-implementation of each survivor reproduces the sweep's Sharpe; all 8 match to 4 decimals. To reproduce: `.venv/bin/python research/2026-12-05/gate_survivors.py`. Seed 20261205; about 75 s.

## Results: 0 of 8 pass

| Survivor | Sharpe | Perm p | Null mean / 95th pct Sharpe | DSR (SR0 = 0.99) | Gate |
|---|---|---|---|---|---|
| QQQ SMA200 long/flat | 1.05 | 0.032 | 0.73 / 1.01 | 0.569 | FAIL |
| QQQ SMA50>SMA200 | 0.96 | 0.087 | 0.73 / 1.01 | 0.464 | FAIL |
| BTC 12m TSMOM (252d) | 0.77 | 0.062 | 0.30 / 0.80 | 0.301 | FAIL |
| SPY SMA200 | 0.77 | 0.168 | 0.61 / 0.91 | 0.244 | FAIL |
| QQQ 12m TSMOM | 0.78 | 0.434 | 0.75 / 1.01 | 0.248 | FAIL |
| SPY 12m TSMOM | 0.70 | 0.318 | 0.62 / 0.90 | 0.181 | FAIL |
| US 12-1 momentum (top decile) | 0.70 | 0.406 | 0.66 / 1.07 | 0.257 | FAIL |
| US 6-1 momentum | 0.62 | 0.568 | 0.66 / 1.06 | 0.208 | FAIL |

Raw output: `gate_results.csv`.

## How to read this

- **Most of each survivor's Sharpe is drift, not timing.** A long/flat rule on a rising asset earns a positive Sharpe even when its timing is random: the null means are 0.6–0.75 for SPY and QQQ. The real Sharpe has to beat that, and only QQQ SMA200 comes close (p = 0.032).
- **The cross-sectional momentum rules show nothing beyond chance on 58 months of data.** The 12-1 sleeve's 0.70 Sharpe is about the null mean (0.66).
- **DSR:** with 47 trials whose Sharpe ratios spread about ±0.45, the expected best-of-47 Sharpe under no skill is about 0.99. None of the survivors is clearly above it.
- **Three live paper sleeves fail the gate:** QQQ SMA200 (30%), BTC 252d TSMOM (15%) and 12-1 momentum (40%).
  - The paper test is pre-registered (PAPER_PLAN_2026-11.md), so **nothing was changed mid-test**.
  - Whether to keep running these sleeves to the 2027-05-30 gate is the owner's decision.
  - What the gate says: the forward test is now the *only* evidence for them, and the research prior is weak.
- **Caveats:**
  - Permuting whole monthly rows keeps the eligibility mask on the real dates.
  - The monthly sample is short (T = 58).
  - Both tests are in-sample, by design: they screen out noise; they do not prove an edge.

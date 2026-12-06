# Project status — as of 2026-12-05

## Update 2026-12-05: no trades yet. Signals OK, scheduler broken (now fixed). Research gate fails all survivors

Details: `DIAGNOSIS_2026-12-05.md`, `research/2026-12-05/GATE_RESULTS.md`.

- **Signals checked live; no bug.**
  - QQQ: 654.91 vs SMA200 684.57, so CASH.
  - BTC: 43,974 vs 66,554 252 days ago, so CASH. Coinbase and Kraken agree.
- **Missed trades: the GitHub cron started 5.5 to 19.5 hours late on 4 of 5 days.**
  - Only 12-03 ran in its window.
  - The **11-30 momentum formation was lost**, and the next one under the rule is 12-31.
  - Wheel signals were missed on 11-30 (GM), 12-01 (GM, WMT) and 12-04 (PFE).
- **Fixes:**
  - Explicit run windows (`portfolio/schedule.py`): outside its window a run skips trading and logs to `logs/run_log.csv`.
  - Cron retries every 10 minutes inside the window.
  - Backup scheduler: launchd on the Mac (`scripts/launchd/`).
  - `checkout ref: main` stops a queued run from re-running the day on stale state.
- **BTC 52,001 → 43,296 is a real move.** The logged prices are within 0.5% of Coinbase. Every BTC trade is now cross-checked against Coinbase and Kraken (2% tolerance), on both the current and the 252-days-ago price.
- **Research gate (new standing rule):** 1,000 bar permutations at p < 0.01, plus Deflated Sharpe > 0.95. **0 of 8 survivors pass**: the best is QQQ SMA200 (p = 0.032, DSR 0.57).
  - The live sleeves (QQQ, BTC, 12-1) were **not** changed mid-test.
  - **Owner decision 2026-12-05:** keep the QQQ, BTC and 12-1 sleeves running on paper, unchanged, to the 2027-05-30 gate. They are marked **UNPROVEN**: they failed the research gate, so the forward test is the only evidence for them.
- **Memecoin lab:**
  - Sleeves A and B have 0 trades in 6 nights: `liquidity<20k` kills 76% of coins, and no coin has reached scoring.
  - BASE ran out of cash by night 3.
  - The rules were not changed. The pre-registered v2 spec, for after the **2026-12-13** gate, is `~/memecoin-lab/docs/V2_SPEC_PREREGISTERED.md`.
  - **Owner approved the v2 spec on 2026-12-05.** It starts automatically after the 12-13 gate report. Paper only.

# Status as of 2026-11-29

## 0. Paper portfolio (PAPER_PLAN_2026-11.md) — BUILT 2026-11-24

Four sleeves on the Alpaca **paper** account ($100K, `portfolio/`), run on
GitHub Actions (`.github/workflows/paper-stocks.yml`, `paper-btc.yml`):

| Sleeve | Rule (fixed, pre-registered) | Schedule | State on 2026-11-24 |
|---|---|---|---|
| QQQ trend 30% **(UNPROVEN: failed the research gate 2026-12-05; runs unchanged to the 2027-05-30 gate)** | hold QQQ when the 15:50 price > SMA200 (SMA includes the latest price) | weekdays 15:50 ET | CASH (637.60 < SMA200 682.42) |
| US 12-1 momentum 40% **(UNPROVEN: as above)** | last trading day: price>$5, 50d $vol>$50M, top decile by 12-1 (cap 30), equal weight | 15:50 ET on the last trading day of the month | first rebalance **2026-11-30** |
| BTC trend 15% **(UNPROVEN: as above)** | hold BTC/USD when price > price **252** days ago (pre-registered correction 2026-11-29) | daily 00:10 UTC | CASH |
| Wheel 15% | `wheel_bot.py` rules unchanged (phantom-fill bug fixed 2026-11-29); sleeve ceiling = 15% of equity in collateral | weekdays 15:50 ET (same job) | no position (KO signal, no liquid strike; INTC vol 122% > 60% ceiling) |

- Logs (append-only, committed by the bot): `logs/trades.csv`,
  `logs/daily_equity.csv` (per sleeve + total + QQQ/SPY/BTC buy-and-hold +
  equal-weight eligible universe), `logs/wheel_bot_trades.csv`. Ledger state: `state/`.
- Idempotency: deterministic `client_order_id` per sleeve/date/symbol/side,
  broker-side adoption of known orders, ledger-vs-broker position check
  (refuses to trade on mismatch), each component marked "checked" before it trades.
- Pre-flight: `python validate_config.py` (35/35 PASS 2026-11-24). Tests: 107 pass.
- P&L: `python -m portfolio.run status` or `logs/daily_equity.csv`.
- Review gates (counted from the first live run, 2026-11-30): 3-month hygiene check
  **2027-02-28**; **6-month PASS/FAIL 2027-05-30** (per sleeve: Sharpe > benchmark AND
  MaxDD ≤ benchmark MaxDD + 10 pts).
- Owner decisions 2026-11-29 (recorded in PAPER_PLAN_2026-11.md): BTC lookback
  252 days (matches the rule that passed research); wheel benchmark = SPY
  buy-and-hold scaled to the 15% sleeve (`bench_wheel_spy`); wheel_bot now
  records CSP/CC positions only on a confirmed fill (cancels unfilled
  remainders; incomplete rolls get a review flag). Repo stays public.
- Memecoin Lab (separate repo `~/memecoin-lab`, paper only, launchd) started
  2026-11-29 22:12; 14-night gate = the report of **2026-12-13 06:35**.
- Weekly review (added 2026-11-29): `.claude/skills/weekly-review/SKILL.md`. `python -m portfolio.review prepare` writes `reviews/results_<date>.md` + a results-only bundle; the `bear-case` subagent (`.claude/agents/bear-case.md`, Read/Write only; a PreToolUse hook `.claude/hooks/bear_case_read_guard.py`, wired in `.claude/settings.json`, blocks every read except `reviews/bear_input_<date>.md` and every non-Read/Write tool for agent_type bear-case) writes `reviews/bear_case_<date>.md` (points B1..Bn: luck / overfitting / cost-blind, per sleeve, citing numbers); `reviews/weekly_review_<date>.md` must answer every point and `python -m portfolio.review check` must print OK. Reads logs only, never trades.
- Workflows went live 2026-11-29 (the Nov 25–27 runs never happened because the
  push was blocked on the gh `workflow` scope). Inception = the first live run.

---

# Earlier status — as of 2026-07-18

One-paragraph version: **every directional strategy tested so far has failed
walk-forward validation and is parked.** The only strategy still standing is
the **wheel bot** — not because it passed anything, but because it has never
been forward-tested: it is *untested, not failed*. Its Alpaca paper path is
verified end-to-end read-only (including live-market strike selection), a
delta-band safety guard was added 2026-07-18 after live data exposed a gap,
and as of the last live check exactly **1 of 12 watchlist names is genuinely
tradeable (INTC)**. **No orders — paper or otherwise — have ever been placed
by any bot in this repo.** The user gate on the first order is still in
effect.

Run `python validate_config.py` before any session that touches this bot
(pre-flight: config consistency + Alpaca paper connection + options level).

---

## 1. Strategy scoreboard

| Strategy | Instruments / timeframe | Walk-forward OOS result | Status |
|---|---|---|---|
| Momentum RS (top-decile cutoff) | US equities, daily | **-3.9% CAGR** (corrected filters, 2021-07→2024-12); original mis-coded filters -0.8%; fixed top-10% benchmark +1.3% (noise) | **FAILED — parked** |
| Momentum RS + SPY>200SMA regime gate | same | **-0.9% CAGR**, 7/7 folds ≤ 0; gate only reduced trading, per-trade edge still negative (-0.61R avg) | **FAILED — closes the book on regime-timing** |
| Mean reversion (z-score) | SPY & QQQ, 15-min | SPY **-80.3%** / QQQ **-73.2%** total OOS; circuit breaker tripped 13/18 folds each | **FAILED — parked** |
| Momentum breakout | BTC/USD, 1-hour | **-50.8%** total OOS, 22% win rate, breaker tripped 8/8 folds; zero edge even at zero cost | **FAILED — parked** |
| Trend following (EMA cross) | GLD & USO, session 4-hour | GLD **-6.5%** / USO **-10.4%** total; GLD lost money over 9 years in which GLD itself ~tripled | **FAILED (thin sample — "no edge detectable") — parked** |
| **Wheel (CSP → covered call)** | 12-name watchlist, ~30 DTE options | **Never walk-forward tested** (backtest is a BS-approximation only, see README honesty section) | **UNTESTED — the only live candidate** |

Evidence for every failed row is in `WALKFORWARD_RESULTS.md` (protocols were
pre-registered; fold tables, trade logs and raw CSV paths are all there). The
multi-instrument suite infrastructure (`bot/`) is built and tested but
`ENABLED = []` in `bot/suite_bot.py` — it trades nothing.

Standing rule (user's): **only walk-forward survivors get paper-traded;
negatives are documented, never re-tuned into passes.** Any strategy revival
requires a new pre-registered hypothesis, justified before running.

## 2. The wheel bot (`wheel_bot.py` + `config.py` + `alpaca_broker.py`)

Mechanics: on a 21-EMA wick+close pullback signal (uptrend only, close >
50-SMA), sell a ~0.30-delta cash-secured put at ~30 DTE; after assignment,
sell ~0.20-delta covered calls. Risk additions beyond the source doc:
earnings avoidance, 10% per-ticker concentration cap, 5% max bid-ask spread,
60% realized-vol ceiling, credit-only rolls, -15% drawdown manual-review
flag, and the shared risk layer (`risk_manager.py`: 5% combined open-risk
ceiling + ticker exclusivity across all strategies).

Two broker backends behind one interface, selected by `WHEEL_BROKER` env
(default `ibkr`):

- **Alpaca paper** — the verified path. Alpaca paper account, ACTIVE, $100K,
  `options_trading_level=3` (wheel needs 1+). Raw REST, no SDK; free `iex`
  stock feed + `indicative` options feed (greeks included). Verified
  end-to-end read-only 2026-07-18 during market hours.
- **IBKR paper** — code intact but blocked: TWS/Gateway has never been
  installed on this machine. User expects it may unblock ~2026-08-10.

Paper-only guards (verified 2026-07-18 by code re-read — see §5): IBKR
refuses any port outside {7497, 4002} and any account not starting `DU`;
Alpaca refuses any host other than `paper-api.alpaca.markets`, any account
not starting `PA`, and options level < 1. Going live would require
deliberately editing both `config.py` and the guard code — intentional
friction.

## 3. Delta-band guard (added 2026-07-18)

**The gap:** live-market testing on 2026-07-18 showed `pick_by_delta`
returned the strike *closest* to 0.30 delta among spread-passing quotes —
with no cap on how far away that could be. When no true ~0.30-delta strike
quoted tightly enough, it would happily return a **0.41–0.46 delta** put
(PFE 25P at 0.458, WMT 113P at 0.408) — near-ATM assignment risk a
"~0.30-delta" strategy never intended.

**The fix:** `config.MAX_DELTA_DISTANCE = 0.08` + pure helper
`wheel_bot.delta_ok()` (epsilon-inclusive boundary, since
`abs(0.38-0.30) > 0.08` in IEEE-754), enforced as a post-loop guard in
**both** broker paths (`pick_contract_by_delta` for IBKR,
`AlpacaBroker.pick_by_delta` for Alpaca), logging `DELTA-BAND REJECT` and
returning no trade. 4 regression tests added; suite 35/35 passing at the
time of the fix.

## 4. Last verified watchlist state (live market hours, 2026-07-18, read-only)

All 12 names resolved expiry **2026-08-14** (~30 DTE). Result: **1 of 12
genuinely tradeable.**

| Outcome | Names | Detail |
|---|---|---|
| **PASS** | **INTC** | 85P, delta -0.306, spread 3.8% of mid — the only true ~0.30-delta, liquid strike |
| Delta-band reject (post-fix) | PFE, WMT | PFE 25P at -0.458 and WMT 113P at -0.408 passed the spread filter but sit outside 0.30 ± 0.08 — rejected with clear log lines |
| Spread / greeks fail | remaining 9 | Dominated by indicative-feed spreads >5% of mid at the nearest-0.30d strikes (e.g. CSCO 15.3%, MRK 19.4%); some strikes missing greeks entirely |

Note the structural implication: on the free `indicative` options feed, the
5% spread filter is the binding constraint for most of the watchlist. Whether
that reflects true illiquidity or feed quality is unresolved.

## 5. Safety posture

- **No orders ever placed** (paper or live) by wheel, momentum, or the
  suite. First-order user gate is still in effect.
- Paper-only guards re-verified by code read 2026-07-18 (this session):
  - `wheel_bot.py` `connect_paper()` — hard-refuses ports outside
    `PAPER_PORTS` {7497, 4002} and accounts not prefixed `DU`.
  - `alpaca_broker.py` — `__init__` refuses any `ALPACA_BASE_URL` whose
    parsed hostname ≠ `paper-api.alpaca.markets`; `connect()` refuses
    accounts not prefixed `PA`, non-ACTIVE/blocked accounts, and options
    level < 1. All order endpoints post to that verified base URL only.
  - `get_broker()` refuses unknown `BROKER` values.
- `validate_config.py` (added 2026-07-18) is the standing pre-flight check:
  config internal consistency + Alpaca paper connection + options level,
  PASS/FAIL summary, read-only.

## 6. Open threads

1. **Wheel forward paper test** — the next milestone, pending explicit user
   go-ahead for a first (paper) order. INTC is the only current candidate,
   and it must also print the 21-EMA entry signal on the day.
2. **IBKR path** — retest after ~2026-08-10 if TWS/Gateway gets installed.
3. **Momentum forward paper account** — reset 2026-07-10 under corrected
   rules; accrues genuinely unseen data. Realistic prior per walk-forward:
   ~flat.
4. **Uncommitted work** — the delta-band fix, `alpaca_broker.py`, `bot/`,
   and doc updates are uncommitted as of 2026-07-18.

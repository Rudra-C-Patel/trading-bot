# Diagnosis, 2026-12-05: zero trades since inception, late runs, the BTC price drop

All data below was read live on 2026-12-06 at about 05:35 UTC, read-only. No orders were placed.

## 1. Why every sleeve is in cash

| Sleeve | Signal inputs | Cash correct? |
|---|---|---|
| QQQ trend | Latest 654.91 vs SMA200 684.57 → CASH. QQQ closed below its SMA200 on every session from 11-24 to 12-04 (closest: 672.16 vs 684.07 on 12-03). | **Yes.** |
| BTC trend | Alpaca now 43,974 vs 252 days ago (2026-03-29 05:35 UTC) 66,554 → CASH. Second sources: Coinbase 43,911 now and 66,613 then; Kraken 43,898 now. | **Yes.** |
| 12-1 momentum | No formation has happened. The first scheduled rebalance was **2026-11-30** (the last trading day of November). No run started inside its window that day: the 11-30 triggers fired at 04:00 ET on 12-01 and exited as "early". The next rebalance under the rule is **2026-12-31**. | **No.** The cash is a scheduler failure, not the signal. |
| Wheel | Only one run was in its window (12-03), and it had no candidates: correct. Days missed because the run never ran in its window, with signals on completed bars: 11-30 GM; 12-01 GM, WMT; **12-04 PFE** (low 28.50 ≤ EMA21 28.57 ≤ close 28.86, EMA rising, close > SMA50 28.67, volatility 24%). These would still have needed to pass the option filters (delta band, spread, earnings). | **Partly.** 3 of 4 missed days had a signal. |

Wheel filter state on 12-04, all 12 watchlist names:
- KO, BAC, XOM, GM, SCHW, WMT: EMA21 not rising.
- CSCO, MRK, GILD, VZ: no wick touch.
- INTC: volatility 125% is above the 60% ceiling.
- PFE: signal.

**Conclusion:** there is no signal bug. The only trades the rules would have made were lost to (2), late or missing runs.

## 2. Scheduling: GitHub cron is not a clock

Actual start times of the stocks job, scheduled for 15:20 or 15:35 ET:

| Start (ET) | Outcome |
|---|---|
| 12-01, 03:59–04:32 (4 runs; 11-30's triggers, about 12.5 hours late) | Before the window: exited, so the 11-30 month-end rebalance was lost |
| 12-02, 10:41–11:22 (4 runs; 12-01's triggers, about 19.5 hours late) | Before the window: exited, so 12-01 was lost |
| none in the 12-02 window | 12-02 lost |
| 12-03, 15:13 | Ran correctly at 15:50 |
| 12-03, 15:42 (queued run) | Checked out the **pre-run** commit, re-ran the day on stale state, then failed to push (rebase conflict). It placed no orders because the signals were cash. |
| 12-04, 20:55–21:37 (4 runs, about 5.5 hours late) | After the window: skipped and wrote only the equity row, so 12-04 was lost |

The BTC job started at 15:52, 21:23, 00:54 and 07:27 UTC. UTC day 12-03 never ran.

**Fixes:**
- `portfolio/schedule.py` defines explicit windows.
  - Stocks: 15:00–15:58 ET.
  - BTC: 00:10–02:00 UTC.
- A run outside its window **skips trading**. It writes a row to the new **`logs/run_log.csv`** with one of: `skip_early`, `skip_late`, `idempotent`, `checked`, `missed_days`, `not_trading_day`, `early_close`, `skip_price_mismatch`.
- **Retry window:** cron triggers every 10 minutes across the window for both DST offsets. The first run inside the window trades, and the rest exit as idempotent.
- **Stale-state fix:** `actions/checkout` now uses `ref: main`, so a queued run sees the state the previous run pushed.
- **Alternative scheduler:**
  - `scripts/launchd/` dispatches the workflows from the Mac: stocks at 15:25 and 15:40 ET, BTC at 00:15 and 01:15 UTC.
  - The dispatcher script is `scripts/dispatch_paper.sh`.
- **Tests:** `tests/test_schedule.py` replays the real start times above.
  - Window boundaries.
  - A late or early run places no orders, does not mark the check, and logs it.
  - Retries trade exactly once.
  - Missed days are listed.

## 3. BTC price: 52,001 → 43,296

The drop is real. The 1-minute closes at the two logged timestamps:

| Time (UTC) | Logged (Alpaca last trade) | Alpaca 1-minute bar | Coinbase 1-minute close | Kraken 1-hour close |
|---|---|---|---|---|
| 12-03 20:50 | 52,001.57 | 52,222.36 | 52,263.59 | 52,453.6 (20:00 bar) |
| 12-05 01:55 | 43,295.80 | 43,154.40 | 43,155.20 | 43,317.8 (01:00 bar) |

Kraken daily closes: 12-02 58,866; 12-03 52,761; 12-04 45,433; 12-05 43,028.

The logged prices are within 0.5% of Coinbase. The gap comes from Alpaca's thin crypto venue, where 1-minute bars often show 0 volume and the last trade can be minutes old. That error is small, but nothing was checking it.

**Fix:**
- Before any BTC trade, both the current price and the 252-days-ago price are checked against Coinbase and Kraken.
- If either differs from the reference median by more than 2%, there is no trade, and the run log records `skip_price_mismatch`.
- If no reference source can be reached, the trade goes ahead and is flagged `UNVERIFIED`.
- Every BTC run logs the comparison.

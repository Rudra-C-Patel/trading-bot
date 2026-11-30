# Paper-trading plan (pre-registered 2026-11-24, owner approved paper orders)

Account: Alpaca PAPER only, $100K. Keep the existing guards in alpaca_broker.py: only paper-api.alpaca.markets, only accounts prefixed PA. No live trading. No changing rules after seeing results; any rule change starts a new pre-registered test.

## Sleeves (fixed rules, from the survivors in RESEARCH_2026-11-24.md)

1. **QQQ trend (30%).** Hold QQQ when the daily close is above its 200-day SMA, otherwise cash. Check once a day at 15:50 ET using the latest price. Trade only when the signal flips.
2. **US momentum (40%).** On the last trading day of each month, take US common stocks with price > $5 and 50-day average dollar volume > $50M. Rank them by 12-1 month return and buy the top decile (cap at 30 names), equal weight. Sell anything that drops out.
3. **BTC trend (15%).** Hold BTC/USD (Alpaca paper crypto) when the price is above its price 252 days ago (corrected 2026-11-29, see below; originally written as 365), otherwise cash. Check daily at 00:10 UTC.
4. **Wheel (15%).** The existing wheel_bot, unchanged, forward test. INTC is the only currently tradeable name.

## Logging (append-only)
- trades.csv: time, sleeve, symbol, side, qty, fill price, reason.
- daily_equity.csv, per sleeve and total.
- Benchmarks logged next to it: QQQ, SPY, BTC buy-and-hold, and an equal-weight eligible universe.

## Review gates
- **At 3 months:** check that execution and logs are clean.
- **At 6 months**, per sleeve: PASS only if it beats its benchmark on Sharpe AND its MaxDD is no worse than the benchmark's MaxDD + 10 points. FAIL means it's parked and documented, never re-tuned.
- Real money only after a PASS AND an owner decision. Not before.

## Not included (failed or untested)
- All the video strategies (ICT sweep, breakout-retest), intraday strategies, reversal, and USO.
- Memecoins: a separate KOL-wallet copy-trade test in paper mode, once the owner sends the wallets, Axiom filters and exit rules.

## Pre-registered corrections (2026-11-29, owner-approved, before any BTC or wheel trade)
1. **BTC lookback: 252 days, not 365.** The rule that passed research was `sweep.py` 12m TSMOM, `c/c.shift(252) > 1` on 365-day-a-year BTC daily bars, so it compares against the price 252 calendar days ago. Sleeve 3 now reads: hold BTC/USD when the price is above its price **252 days ago**, otherwise cash. This aligns the paper test with the rule that was actually tested. It is not a tuning change. No BTC order had been placed when it was made (the signal was CASH under both lookbacks).
2. **Benchmarks per sleeve** for the 6-month gate: QQQ trend → QQQ buy-and-hold; US momentum → equal-weight eligible universe; BTC trend → BTC buy-and-hold; **wheel → SPY buy-and-hold, scaled to the 15% sleeve** (`bench_wheel_spy` in daily_equity.csv).
3. **Wheel bug fix (not a rule change):** wheel_bot used to record a short put (and a covered call) in state when the order was placed, so an unfilled limit order left a phantom position. It now waits for the fill, cancels any unfilled remainder, and records only the filled contracts at the fill price.

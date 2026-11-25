# Memecoin Lab: paper-only forward test (owner approved 2026-11-24)

Purpose: find out whether the rug filters and exit rules from the "Grok Bot Overnight Desk 2.0" prompt (@savipww) make money. Measure it, don't trust the claim. No real money, no clicking FOMO, no referral links.

## Hard rules
- READ-ONLY public data. Sources:
  - PumpPortal websocket (subscribeMigration + subscribeNewToken; free streams only)
  - DexScreener /tokens/v1/solana/{mints}
  - RugCheck /v1/tokens/{mint}/report and /insiders/graph
  - Solana RPC (getAccountInfo, getTokenLargestAccounts, getProgramAccounts) through a free RPC key the owner supplies via .env
- No wallet, no private key, no seed phrase, no exchange or FOMO login, no browser automation, no order placement of any kind.
- No fomo.family links and no referral codes anywhere.
- Respect rate limits. DexScreener stays under 250 requests/min with batched mints.

## Pipeline (all paper)
1. **Scanner.** Track every coin that graduates to PumpSwap. Kill it on the first hit of any of these:
   - liquidity < $20k
   - top10 > 25% (pool and curve excluded)
   - 1h change > +200%
   - copycat of a coin that already ran today
   - holders shrinking over the last 10 min
   
   A coin passes at pool age ≥ 10 min, or drops after 60 min.
2. **Analyst (8 layers; the first red layer rejects):**
   1. mint authority revoked
   2. freeze authority revoked
   3. dev holds < 5%, hasn't sold, and has no prior rugs
   4. top10 < 25%
   5. LP burned/locked ≥ 99%
   6. pool age ≥ 10 min
   7. biggest bundle < 5 wallets and insiders < 15%
   8. no delegate across > 10 holder accounts
   
   Then a score from 0–100 (alive / organic / flush / chase, per the spec), where a pass is ≥ 70. Social = off.
3. **Market mode.** RED (no new entries) when BTC 1h ≤ -2.5%, SOL 1h ≤ -4%, or either 4h ≤ -7%.
4. **Paper entry.** Dip entry: price ≤ 10-min high × 0.85 within 30 min, with sells5m ≤ 1.5× buys5m. Skip if the dip is > 35% (crash). Size = cash × 3% / 25% (12% of $100 starting cash). Apply the fee model: < $5 → $0.10; $5–47.50 → 2%; $47.50–190 → $0.95; > $190 → 0.45%. Add a slippage assumption of 2% per side.
5. **Paper exits (poll every 5 s):**
   - stop -25%
   - take profit 50% at 2.0× (1.5× in RED)
   - trail 40% off the peak (25% in RED)
   - time stop 3 h if below +5%
   - liquidity pulled ≥ 80% → exit at 0
   - dev balance -50% → exit
   - lock time 06:30 → sell all
6. **Counterfactual log.** For EVERY graduated coin (passed or killed), record price at +1h, +6h and the max multiple in 6h. That shows whether the filters actually help, or just skip the winners.

## Output
- SQLite + nightly report (markdown in the vault Daily note + CSV):
  - trades
  - P&L after fees and slippage
  - win rate
  - expectancy per trade
  - max drawdown
  - kills by reason
  - "skipped coins that ran 2×+"
- **Decision gate after 14 nights:**
  - Expectancy per trade > 0 after fees + slippage, AND > 30 trades, AND not driven by a single trade (remove the best trade and expectancy is still > 0) → owner may consider a tiny live test.
  - Otherwise FAIL, documented and not re-tuned.

## Run
One always-on Python 3.12 asyncio process on the Mac (launchd, restart on crash) that writes heartbeats. Optional: a simple local status page. No public ports.

## Sleeve B: owner's own playbook (vault Areas/Finance/Memecoin-Playbook.md), paper only
Run it in parallel with Sleeve A (the savip filters) on the same data, and log each sleeve separately.

**Universe:** migrated (graduated) Solana coins only. Skip new pairs.

**Entry gate (all must pass):**
- Market cap $400k–$1M.
- No single wallet holds more than 5%. This counts the dev/creator but excludes the pool and the curve.
- Top 10 holders under 25%.
- The dev hasn't sold.
- Mint and freeze authority are both revoked.
- LP is burned or locked at 99% or more.
- Bundler/insider share under 15%. This is the gate CHOO failed at 28.1%.
- Vamp guard: if 2 or more Solana tokens share the same ticker, trade only the one with the most liquidity, and log "vamp risk".
- Market mode is not RED.

**Exits:** the owner never filled in these numbers, so use Sleeve A's exits:
- Stop at -25%.
- Sell 50% at 2x, then trail the rest by 40%.
- Time stop at 3h.
- Liquidity pull or dev dump means exit immediately.

**Size:** 3% risk per trade, the same as Sleeve A.

**Not automated:** the catalyst/narrative thesis needs a human. Log the coins that pass the gate as "thesis candidates" in the nightly report so the owner can write a thesis in Trench Desk.

**Report:** Sleeve A vs Sleeve B vs "buy every graduated coin at 10 min" as a baseline, all after fees and slippage. Same 14-night gate for each.

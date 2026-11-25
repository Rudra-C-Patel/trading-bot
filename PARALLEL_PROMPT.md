You are running in parallel with another Claude Code session that is working on ~/dealership-revenue-engine. Don't touch that repo.

Read CURRENT_STATUS.md, RESEARCH_2026-11-24.md, PAPER_PLAN_2026-11.md and MEMECOIN_LAB_SPEC.md. I approve PAPER orders only. Real money stays off everywhere. Do these two jobs in order, one at a time, with proof after each step.

JOB 1 — STOCK/CRYPTO PAPER PORTFOLIO (this repo)
1. Commit the uncommitted work and research/2026-11-24/.
2. Implement the 4 sleeves exactly as written in PAPER_PLAN_2026-11.md: QQQ SMA200 trend 30%, US 12-1 momentum 40%, BTC 12m trend 15%, and the existing wheel 15%.
   - Keep every paper-only guard in alpaca_broker.py.
   - Size by % of account equity.
   - It must be idempotent: a re-run never double-trades.
3. Logging:
   - trades.csv
   - daily_equity.csv, per sleeve and total
   - benchmarks: QQQ, SPY, BTC buy and hold, and the equal-weight eligible universe
4. Schedule it on GitHub Actions:
   - stocks: weekdays 15:50 ET
   - momentum rebalance: last trading day of the month
   - BTC: daily 00:10 UTC
   Store the Alpaca paper keys with `gh secret set`, reading them from .env. Never print them. Logs commit back to the repo.
5. Write tests for signals, sizing, idempotency and the paper-only guards. Run validate_config.py.
6. Do a dry run first that prints today's would-be orders. Then place the first PAPER orders, confirm the fills in Alpaca paper, and show me the positions.

JOB 2 — MEMECOIN LAB (new repo ~/memecoin-lab)
Build MEMECOIN_LAB_SPEC.md exactly as written: Sleeve A (savip filters), Sleeve B (my playbook), and the buy-everything baseline, plus the counterfactual log.
- PAPER ONLY. No wallet, no keys, no FOMO, no browser automation, no referral links, no orders of any kind.
- Ask me once for a free Solana RPC key (e.g. Helius) and put it in .env. Never print it.
- Save one raw sample per data source as proof it works.
- Write tests for every filter, the score, the fee/slippage model, and every exit rule.
- Run it under launchd so it restarts if it crashes.
- Nightly report goes to ~/PersonalBrain/Daily/{date}.md and a CSV.

RULES
- Don't change any strategy rule or threshold. If something can't be done as written (an Alpaca crypto or options limit, a data source that's down), stop and tell me. Don't substitute.
- If usage runs low, finish the current step cleanly, write progress to CURRENT_STATUS.md, and stop. I'll say "continue".
- End with:
  - what's live
  - the schedules
  - how to see P&L for each one
  - the date of each review gate (6 months for stocks, 14 nights for memecoins)

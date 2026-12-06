#!/bin/bash
# Backup scheduler for the paper workflows (2026-12-05). GitHub cron is
# best-effort (first live week: stocks job started 5.5 to 19.5 h late on
# 4 of 5 days), so
# launchd on the owner's Mac also dispatches the workflow inside its
# window. The runner decides from its own clock whether to trade
# (portfolio/schedule.py), and it is idempotent, so a dispatch that
# duplicates a cron run costs one no-op job. Alpaca PAPER only.
#   usage: dispatch_paper.sh stocks|btc
set -euo pipefail
job="${1:?stocks|btc}"
case "$job" in
  stocks|btc) ;;
  *) echo "unknown job $job" >&2; exit 2 ;;
esac
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
log="$HOME/Library/Logs/trading-bot-dispatch.log"
ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
if out=$(gh workflow run "paper-$job.yml" --repo Rudra-C-Patel/trading-bot \
           --ref main -f dry_run=false 2>&1); then
  echo "$ts dispatched paper-$job ok $out" >> "$log"
else
  echo "$ts dispatch paper-$job FAILED: $out" >> "$log"
  exit 1
fi

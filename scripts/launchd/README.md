# Backup scheduler (launchd, owner's Mac)

GitHub Actions cron is best-effort; these two agents also dispatch the
paper workflows inside their windows via `scripts/dispatch_paper.sh`
(`gh workflow run ... -f dry_run=false`). The runner enforces the window
itself and is idempotent, so extra dispatches are harmless no-ops.

| Agent | Local time (Mac is US/Pacific) | = |
|---|---|---|
| `local.trading-bot.paper-stocks` | Mon-Fri 12:25, 12:40 | 15:25, 15:40 ET (both DST seasons) |
| `local.trading-bot.paper-btc` | daily 16:15, 17:15 | 00:15 + 01:15 UTC (PST); 23:15 (skip, logged) + 00:15 UTC (PDT) |

Install / remove:

    cp scripts/launchd/*.plist ~/Library/LaunchAgents/
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.trading-bot.paper-stocks.plist
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.trading-bot.paper-btc.plist
    launchctl bootout gui/$(id -u)/local.trading-bot.paper-stocks   # remove

Dispatch log: `~/Library/Logs/trading-bot-dispatch.log`. A sleeping Mac
skips its dispatch (launchd runs a missed calendar job on wake, and the
runner then skips if it is outside the window); the GitHub cron retries
are the primary path.

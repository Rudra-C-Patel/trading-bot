"""Run windows + the run log. Pure logic, no network.

GitHub Actions cron is best-effort: in the first live week (Nov 30 -
Dec 4 2026) the 15:20 ET trigger started 12.5 to 19.5 hours late (04:00
and 10:41 ET the next day, or 20:55 ET), and one day on time. A run
must therefore decide for itself whether it is inside its window, and
every decision -- trade, skip, idempotent exit -- is written to
logs/run_log.csv so a missed day is visible in the repo, not only in an
Actions log that expires.

Windows (fixed rules from PAPER_PLAN_2026-11.md: the stock check is at
15:50 ET, the BTC check at 00:10 UTC):
  stocks: start < 15:00 ET            -> skip_early (wrong DST twin / early fire)
          15:00 <= start < 15:50 ET   -> precompute, sleep to 15:50, trade
          15:50 <= start <= 15:58 ET  -> trade now
          start > 15:58 ET            -> skip_late
  btc:    00:10 <= start < 02:00 UTC  -> trade; otherwise skip_early/skip_late
"""
from __future__ import annotations

import csv
import os
from datetime import date, datetime, time, timezone

from . import settings as S

RUN_LOG_FIELDS = ["time_utc", "job", "local_time", "action", "detail"]


def _t(hm: tuple[int, int]) -> time:
    return time(hm[0], hm[1])


def stock_window(now_et: datetime) -> str:
    """'skip_early' | 'wait' | 'now' | 'skip_late' for a run starting at
    `now_et` (America/New_York wall clock)."""
    t = now_et.time().replace(tzinfo=None)
    if t < _t(S.STOCK_WINDOW_EARLIEST_ET):
        return "skip_early"
    if t < _t(S.STOCK_CHECK_ET):
        return "wait"
    if t <= _t(S.STOCK_WINDOW_LATEST_ET).replace(second=59):
        return "now"
    return "skip_late"


def btc_window(now_utc: datetime) -> str:
    """'skip_early' | 'now' | 'skip_late' for a BTC run starting at
    `now_utc`."""
    t = now_utc.time().replace(tzinfo=None)
    if t < _t(S.BTC_CHECK_UTC):
        return "skip_early"
    if t < _t(S.BTC_WINDOW_LATEST_UTC):
        return "now"
    return "skip_late"


def missed_days(trading_days: list[date], last_checked: str | None,
                today: date, inception: str | None) -> list[date]:
    """Trading days strictly between the last checked day (or inception)
    and today that were never checked."""
    if last_checked:
        lo = date.fromisoformat(last_checked)
        return [d for d in trading_days if lo < d < today]
    if inception:
        lo = date.fromisoformat(inception)
        return [d for d in trading_days if lo <= d < today]
    return []


def run_log_path() -> str:
    return os.path.join(S.LOG_DIR, "run_log.csv")


def log_run(job: str, now: datetime, action: str, detail: str = "",
            dry_run: bool = False) -> dict:
    """Append one row to logs/run_log.csv (never in a dry run) and print
    it. Returns the row."""
    row = {"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "job": job, "local_time": now.isoformat(timespec="seconds"),
           "action": action, "detail": detail}
    print(f"[run_log] {job} {action}: {detail}", flush=True)
    if dry_run:
        return row
    p = run_log_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RUN_LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row

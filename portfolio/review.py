"""Weekly review with an adversarial bear case. PAPER ONLY; reads logs,
never trades, never changes a rule.

    python -m portfolio.review prepare  [--date YYYY-MM-DD]
    python -m portfolio.review scaffold [--date YYYY-MM-DD]
    python -m portfolio.review check    [--date YYYY-MM-DD]

Flow (see .claude/skills/weekly-review/SKILL.md):
  1. prepare  -> reviews/results_<date>.md  (mechanical stats, no prose)
                 reviews/bear_input_<date>.md (the results files verbatim;
                 the ONLY thing the bear-case subagent may read)
  2. the `bear-case` subagent reads the bundle and writes
     reviews/bear_case_<date>.md (points B1..Bn, each tagged by sleeve and
     luck | overfitting | cost-blind, citing numbers from the files)
  3. scaffold -> reviews/weekly_review_<date>.md with one response stub per
     bear point
  4. the reviewer answers every point; check exits non-zero until each
     point has a verdict and a reason, and the bear case matches the
     current bundle (sha256).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import os
import re
import sys
from datetime import date as _date

from . import ledger
from . import settings as S

REVIEW_DIR = os.path.join(S.ROOT, "reviews")

SLEEVES = ("qqq", "momentum", "btc", "wheel")
BENCH = {"qqq": "bench_qqq", "momentum": "bench_ew_eligible",
         "btc": "bench_btc", "wheel": "bench_wheel_spy"}
KINDS = ("luck", "overfitting", "cost-blind")
VERDICTS = ("Accepted", "Partly accepted", "Rebutted", "Open")
RESULT_LOGS = ("daily_equity.csv", "trades.csv", "wheel_bot_trades.csv")
TRADING_DAYS = 252

# Factual column meanings only. No rules, no expectations, no conclusions.
LEGEND = """\
daily_equity.csv: one row per logged day. `qqq`, `momentum`, `btc`, `wheel`
are each sleeve's dollar value; `total_equity` is the account. Each sleeve is
compared with one benchmark column: qqq -> bench_qqq, momentum ->
bench_ew_eligible, btc -> bench_btc, wheel -> bench_wheel_spy. bench_* columns
are levels (ratio to the first day) except bench_wheel_spy, which is dollars.
trades.csv: one row per fill (sleeve, symbol, side, qty, fill_price). No
commission or slippage column is recorded.
wheel_bot_trades.csv: one row per option/stock event of the wheel sleeve;
cash_impact is dollars.
results_<date>.md: statistics computed mechanically from the files above.
"""


# -- paths -------------------------------------------------------------------

def results_path(d: str) -> str:
    return os.path.join(REVIEW_DIR, f"results_{d}.md")


def bundle_path(d: str) -> str:
    return os.path.join(REVIEW_DIR, f"bear_input_{d}.md")


def bear_case_path(d: str) -> str:
    return os.path.join(REVIEW_DIR, f"bear_case_{d}.md")


def review_path(d: str) -> str:
    return os.path.join(REVIEW_DIR, f"weekly_review_{d}.md")


def bundle_sources(d: str) -> list[str]:
    return [os.path.join(S.LOG_DIR, f) for f in RESULT_LOGS] + [results_path(d)]


# -- stats -------------------------------------------------------------------

def _read_csv(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def load_equity() -> list[dict]:
    return _read_csv(ledger.equity_path())


def _series(rows: list[dict], col: str) -> list[float]:
    out = []
    for r in rows:
        try:
            out.append(float(r[col]))
        except (KeyError, TypeError, ValueError):
            pass
    return out


def _metrics(xs: list[float]) -> dict:
    rets = [b / a - 1 for a, b in zip(xs, xs[1:]) if a]
    m = {"n_returns": len(rets), "total_return": None, "ann_vol": None,
         "sharpe": None, "max_dd": None, "best_day": None, "worst_day": None}
    if not rets:
        return m
    m["total_return"] = xs[-1] / xs[0] - 1
    peak, dd = xs[0], 0.0
    for x in xs:
        peak = max(peak, x)
        dd = min(dd, x / peak - 1)
    m["max_dd"] = dd
    m["best_day"], m["worst_day"] = max(rets), min(rets)
    if len(rets) > 1:
        mu = sum(rets) / len(rets)
        sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
        m["ann_vol"] = sd * math.sqrt(TRADING_DAYS)
        m["sharpe"] = mu / sd * math.sqrt(TRADING_DAYS) if sd else None
    return m


def sleeve_stats(rows: list[dict]) -> dict:
    out = {}
    for s in SLEEVES:
        m = _metrics(_series(rows, s))
        b = _metrics(_series(rows, BENCH[s]))
        m.update({f"bench_{k}": v for k, v in b.items() if k != "n_returns"})
        m["bench_n_returns"] = b["n_returns"]
        out[s] = m
    return out


def trade_stats(rows: list[dict]) -> dict:
    start = {s: (_series(rows, s) or [None])[0] for s in SLEEVES}
    out = {s: {"fills": 0, "notional": 0.0, "turnover": None}
           for s in SLEEVES}
    for t in _read_csv(ledger.trades_path()):
        s = t.get("sleeve")
        if s not in out:
            continue
        out[s]["fills"] += 1
        out[s]["notional"] += abs(float(t["qty"]) * float(t["fill_price"]))
    wheel = _read_csv(os.path.join(S.LOG_DIR, "wheel_bot_trades.csv"))
    out["wheel"]["fills"] += len(wheel)
    out["wheel"]["cash_impact"] = sum(float(w.get("cash_impact") or 0)
                                      for w in wheel)
    for s in SLEEVES:
        if start[s]:
            out[s]["turnover"] = out[s]["notional"] / start[s]
    return out


def _f(x, pct=True):
    if x is None:
        return "n/a"
    return f"{x:+.2%}" if pct else f"{x:.2f}"


def render_results(d: str) -> str:
    rows = load_equity()
    st, tr = sleeve_stats(rows), trade_stats(rows)
    span = f"{rows[0]['date']} .. {rows[-1]['date']}" if rows else "none"
    lines = [f"# Results {d}", "",
             "Computed mechanically from logs/daily_equity.csv, "
             "logs/trades.csv, logs/wheel_bot_trades.csv. Daily returns, "
             f"Sharpe annualised by sqrt({TRADING_DAYS}), rf = 0.", "",
             f"Rows: {len(rows)} ({span})", ""]
    if not rows:
        lines += ["no daily_equity rows yet", ""]
    lines += ["| sleeve | benchmark | n | return | bench return | Sharpe | "
              "bench Sharpe | ann vol | bench ann vol | MaxDD | bench MaxDD "
              "| best day | worst day |",
              "|" + "---|" * 13]
    for s in SLEEVES:
        m = st[s]
        lines.append(
            f"| {s} | {BENCH[s]} | {m['n_returns']} | {_f(m['total_return'])}"
            f" | {_f(m['bench_total_return'])} | {_f(m['sharpe'], False)}"
            f" | {_f(m['bench_sharpe'], False)} | {_f(m['ann_vol'])}"
            f" | {_f(m['bench_ann_vol'])} | {_f(m['max_dd'])}"
            f" | {_f(m['bench_max_dd'])} | {_f(m['best_day'])}"
            f" | {_f(m['worst_day'])} |")
    lines += ["", "| sleeve | fills | notional traded $ | turnover (x start "
              "value) |", "|---|---|---|---|"]
    for s in SLEEVES:
        t = tr[s]
        lines.append(f"| {s} | {t['fills']} | {t['notional']:,.2f} | "
                     f"{_f(t['turnover'], False)} |")
    lines += ["", f"wheel cash_impact sum: ${tr['wheel']['cash_impact']:,.2f}",
              ""]
    return "\n".join(lines)


# -- bundle ------------------------------------------------------------------

def _assert_results_only(paths: list[str], d: str):
    allowed = {os.path.realpath(p) for p in bundle_sources(d)}
    for p in paths:
        if os.path.realpath(p) not in allowed:
            raise ValueError(f"not a results file, refusing to bundle: {p}")


def build_bundle(d: str) -> str:
    srcs = bundle_sources(d)
    _assert_results_only(srcs, d)
    parts = [f"# Bear-case input {d}", "",
             "Results files only, verbatim.", "", "## Column legend", "",
             LEGEND]
    for p in srcs:
        name = os.path.basename(p)
        body = open(p).read() if os.path.exists(p) else "(file absent)\n"
        fence = "```csv" if name.endswith(".csv") else "```markdown"
        parts += [f"## {name}", "", fence, body.rstrip("\n"), "```", ""]
    return "\n".join(parts)


def bundle_sha256(d: str) -> str:
    with open(bundle_path(d), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def prepare(d: str) -> str:
    os.makedirs(REVIEW_DIR, exist_ok=True)
    with open(results_path(d), "w") as f:
        f.write(render_results(d))
    with open(bundle_path(d), "w") as f:
        f.write(build_bundle(d))
    return bundle_path(d)


# -- bear case + responses ---------------------------------------------------

_BEAR_HEAD = re.compile(r"^###\s+(B\d+)\s+\[([^\]]+)\]\s+\[([^\]]+)\]",
                        re.M)
_RESP_HEAD = re.compile(r"^###\s+(B\d+)\s+--\s+(.*?)\s*$", re.M)
RESP_SECTION = "## Response to bear case"


def _blocks(text: str, rx: re.Pattern) -> list[tuple[re.Match, str]]:
    ms = list(rx.finditer(text))
    out = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        body = text[m.end():end]
        body = re.split(r"^## ", body, flags=re.M)[0]
        out.append((m, body.strip()))
    return out


def parse_bear(text: str) -> list[dict]:
    return [{"id": m.group(1), "sleeve": m.group(2).strip(),
             "kind": m.group(3).strip(), "body": body}
            for m, body in _blocks(text, _BEAR_HEAD)]


def parse_responses(text: str) -> dict[str, dict]:
    if RESP_SECTION not in text:
        return {}
    sec = text.split(RESP_SECTION, 1)[1]
    return {m.group(1): {"verdict": m.group(2), "body": body}
            for m, body in _blocks(sec, _RESP_HEAD)}


def scaffold(d: str) -> str:
    p = review_path(d)
    if os.path.exists(p):
        raise FileExistsError(p)
    pts = parse_bear(open(bear_case_path(d)).read())
    lines = [f"# Weekly review {d}", "", "Paper only. Stats: "
             f"[results_{d}.md](results_{d}.md). Bear case: "
             f"[bear_case_{d}.md](bear_case_{d}.md).", "",
             "## Summary", "", "TODO", "", RESP_SECTION, "",
             f"Verdict per point: {' | '.join(VERDICTS)}. Each answer cites "
             "numbers; 'Open' says what data would settle it.", ""]
    for pt in pts:
        lines += [f"### {pt['id']} -- TODO", "TODO", ""]
    with open(p, "w") as f:
        f.write("\n".join(lines))
    return p


def check(d: str) -> list[str]:
    errs = []
    if not os.path.exists(bundle_path(d)):
        return [f"bundle missing: run prepare --date {d}"]
    if not os.path.exists(bear_case_path(d)):
        return [f"bear case missing: {bear_case_path(d)}"]
    bear = open(bear_case_path(d)).read()
    m = re.search(r"^input-sha256:\s*([0-9a-f]{64})\s*$", bear, re.M)
    if not m or m.group(1) != bundle_sha256(d):
        errs.append("bear case input-sha256 does not match the current "
                    "bundle (re-run the bear-case agent on this bundle)")
    pts = parse_bear(bear)
    if not pts:
        errs.append("bear case has no points (### B<n> [sleeve] [kind])")
    for pt in pts:
        if pt["sleeve"] not in SLEEVES or pt["kind"] not in KINDS:
            errs.append(f"{pt['id']}: bad tag [{pt['sleeve']}] "
                        f"[{pt['kind']}]")
        if not (re.search(r"\d", pt["body"]) and any(
                n in pt["body"] for n in RESULT_LOGS + ("results_",))):
            errs.append(f"{pt['id']}: must cite a results file and a number")
    for s in SLEEVES:
        if not any(p["sleeve"] == s for p in pts):
            errs.append(f"{s}: no bear point for this sleeve")
    ids = [p["id"] for p in pts]
    if len(ids) != len(set(ids)):
        errs.append("bear case has duplicate point ids")

    if not os.path.exists(review_path(d)):
        errs.append(f"weekly review missing: {review_path(d)} "
                    f"(run scaffold --date {d})")
        return errs
    resp = parse_responses(open(review_path(d)).read())
    for i in ids:
        r = resp.get(i)
        if r is None or r["verdict"] == "TODO" or not r["body"] \
                or "TODO" in r["body"]:
            errs.append(f"{i}: unanswered in weekly review")
        elif r["verdict"] not in VERDICTS:
            errs.append(f"{i}: verdict '{r['verdict']}' not one of "
                        f"{', '.join(VERDICTS)}")
    for i in resp:
        if i not in ids:
            errs.append(f"{i}: answered but not in bear case")
    return errs


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("cmd", choices=["prepare", "scaffold", "check"])
    p.add_argument("--date", default=_date.today().isoformat())
    a = p.parse_args(argv)
    if a.cmd == "prepare":
        b = prepare(a.date)
        print(f"results: {results_path(a.date)}\nbundle:  {b}\n"
              f"sha256:  {bundle_sha256(a.date)}")
    elif a.cmd == "scaffold":
        print(scaffold(a.date))
    else:
        errs = check(a.date)
        for e in errs:
            print("FAIL", e)
        print("OK: every bear point answered" if not errs
              else f"{len(errs)} problem(s)")
        sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()

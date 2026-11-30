"""Weekly review + adversarial bear case (portfolio/review.py).
Offline: every log is a small fixture written to tmp_path."""

import csv
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from portfolio import ledger                     # noqa: E402
from portfolio import review as R                # noqa: E402
from portfolio import settings as S              # noqa: E402

D = "2026-12-04"


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(S, "LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(R, "REVIEW_DIR", str(tmp_path / "reviews"))
    return tmp_path


def _write_equity(rows):
    for r in rows:
        ledger.append_equity(r)


def _row(d, qqq, mom, btc, wheel, bq, bew, bb, bw):
    return {"date": d, "total_equity": qqq + mom + btc + wheel, "qqq": qqq,
            "momentum": mom, "btc": btc, "wheel": wheel, "bench_qqq": bq,
            "bench_ew_eligible": bew, "bench_btc": bb, "bench_wheel_spy": bw}


EQ = [_row("2026-11-30", 30000, 40000, 15000, 15000, 1.00, 1.00, 1.00, 15000),
      _row("2026-12-01", 30300, 40400, 14000, 15010, 1.01, 1.02, 0.95, 15100),
      _row("2026-12-02", 30000, 40800, 14500, 15020, 0.99, 1.03, 0.97, 14900),
      _row("2026-12-03", 30600, 40200, 15500, 15030, 1.02, 1.01, 1.04, 15200)]


def _trade(sleeve, sym, side, qty, px):
    ledger._append(ledger.trades_path(), ledger.TRADE_FIELDS,
                   {"time_utc": "2026-11-30T20:51:00+00:00", "sleeve": sleeve,
                    "symbol": sym, "side": side, "qty": qty,
                    "fill_price": px, "reason": "x"})


GOOD_BEAR = """# Bear case -- {d}
input-sha256: {h}

### B1 [qqq] [luck]
3 daily returns in daily_equity.csv; Sharpe on n=3 is noise.

### B2 [momentum] [cost-blind]
trades.csv shows 2 fills, turnover 0.5x with no costs logged.

### B3 [btc] [overfitting]
btc fell to 14000 in daily_equity.csv then recovered; lookback was changed.

### B4 [wheel] [luck]
wheel_bot_trades.csv has 0 rows; +0.2% is idle cash drift.
"""


def _prepare():
    _write_equity(EQ)
    _trade("momentum", "AAA", "buy", 100, 100.0)
    _trade("momentum", "BBB", "buy", 100, 100.0)
    return R.prepare(D)


def _save_bear(text=None):
    h = R.bundle_sha256(D)
    p = pathlib.Path(R.bear_case_path(D))
    p.write_text((text or GOOD_BEAR).format(d=D, h=h))
    return p


# ---------------------------------------------------------------------------
# Stats are mechanical and computed from the results files only
# ---------------------------------------------------------------------------

def test_stats_per_sleeve_vs_its_benchmark():
    _write_equity(EQ)
    st = R.sleeve_stats(R.load_equity())
    assert set(st) == {"qqq", "momentum", "btc", "wheel"}
    assert st["qqq"]["n_returns"] == 3
    assert st["qqq"]["total_return"] == pytest.approx(0.02)
    assert st["qqq"]["bench_total_return"] == pytest.approx(0.02)
    assert st["btc"]["max_dd"] == pytest.approx(14000 / 15000 - 1)
    assert st["btc"]["bench_max_dd"] == pytest.approx(-0.05)
    assert st["wheel"]["bench_total_return"] == pytest.approx(200 / 15000)


def test_stats_handle_empty_logs():
    st = R.sleeve_stats(R.load_equity())
    assert all(v["n_returns"] == 0 for v in st.values())
    assert "no daily_equity rows" in R.render_results(D)


def test_turnover_counts_fills_per_sleeve():
    _write_equity(EQ)
    _trade("momentum", "AAA", "buy", 100, 100.0)
    _trade("momentum", "AAA", "sell", 100, 101.0)
    t = R.trade_stats(R.load_equity())
    assert t["momentum"]["fills"] == 2
    assert t["momentum"]["notional"] == pytest.approx(20100.0)
    assert t["momentum"]["turnover"] == pytest.approx(20100 / 40000)
    assert t["qqq"]["fills"] == 0


# ---------------------------------------------------------------------------
# The bear bundle holds ONLY results files -- no code, no conclusions
# ---------------------------------------------------------------------------

def test_bundle_contains_only_results_files(tmp_dirs):
    _write_equity(EQ)
    (tmp_dirs / "logs" / "notes.md").write_text("I think QQQ trend is real")
    (tmp_dirs / "logs" / "strategy.py").write_text("SECRET_RULE = 1")
    R.prepare(D)
    b = pathlib.Path(R.bundle_path(D)).read_text()
    assert "I think QQQ trend is real" not in b
    assert "SECRET_RULE" not in b
    names = R.bundle_sources(D)
    assert [pathlib.Path(p).name for p in names] == [
        "daily_equity.csv", "trades.csv", "wheel_bot_trades.csv",
        f"results_{D}.md"]
    assert "2026-12-03" in b                       # raw rows are in it


def test_bundle_excludes_weekly_review_and_prior_bear_cases():
    _prepare()
    pathlib.Path(R.review_path("2026-11-27")).write_text("CONCLUSION: fine")
    pathlib.Path(R.bear_case_path("2026-11-27")).write_text("OLD BEAR")
    R.prepare(D)
    b = pathlib.Path(R.bundle_path(D)).read_text()
    assert "CONCLUSION" not in b and "OLD BEAR" not in b


def test_bundle_refuses_non_results_source(tmp_dirs):
    with pytest.raises(ValueError):
        R._assert_results_only([str(ROOT / "portfolio" / "signals.py")], D)


def test_bundle_has_no_strategy_rule_text():
    _prepare()
    b = pathlib.Path(R.bundle_path(D)).read_text().lower()
    for word in ("sma", "200-day", "12-1", "decile", "lookback", "delta",
                 "pullback", "pass", "fail"):
        assert word not in b, word


# ---------------------------------------------------------------------------
# Bear case format + weekly review must answer every point
# ---------------------------------------------------------------------------

def test_parse_bear_points():
    _prepare()
    _save_bear()
    pts = R.parse_bear(pathlib.Path(R.bear_case_path(D)).read_text())
    assert [p["id"] for p in pts] == ["B1", "B2", "B3", "B4"]
    assert pts[1]["sleeve"] == "momentum" and pts[1]["kind"] == "cost-blind"


def test_scaffold_has_one_stub_per_point_and_check_fails_until_answered():
    _prepare()
    _save_bear()
    R.scaffold(D)
    errs = R.check(D)
    assert any("B1" in e and "unanswered" in e for e in errs)
    assert len([e for e in errs if "unanswered" in e]) == 4


def _answer_all(verdicts=("Rebutted", "Accepted", "Open", "Partly accepted")):
    p = pathlib.Path(R.review_path(D))
    txt = p.read_text()
    for i, v in enumerate(verdicts, 1):
        txt = txt.replace(f"### B{i} -- TODO\nTODO",
                          f"### B{i} -- {v}\nn=3 is small; agreed, see gate.")
    p.write_text(txt)


def test_check_passes_when_every_point_answered():
    _prepare()
    _save_bear()
    R.scaffold(D)
    _answer_all()
    assert R.check(D) == []


def test_check_fails_on_missing_response():
    _prepare()
    _save_bear()
    R.scaffold(D)
    _answer_all()
    p = pathlib.Path(R.review_path(D))
    p.write_text(p.read_text().replace("### B3 -- Open", "### B9 -- Open"))
    errs = R.check(D)
    assert any("B3" in e for e in errs)
    assert any("B9" in e and "not in bear case" in e for e in errs)


def test_check_fails_on_empty_or_bad_verdict():
    _prepare()
    _save_bear()
    R.scaffold(D)
    _answer_all(("Rebutted", "Sure", "Open", "Accepted"))
    assert any("B2" in e and "verdict" in e for e in R.check(D))


def test_check_requires_bear_case_and_review():
    _prepare()
    assert any("bear case missing" in e for e in R.check(D))
    _save_bear()
    assert any("weekly review missing" in e for e in R.check(D))


def test_check_rejects_bear_case_written_against_other_bundle():
    _prepare()
    _save_bear()
    R.scaffold(D)
    _answer_all()
    _trade("qqq", "QQQ", "buy", 1, 600.0)         # results changed after
    R.prepare(D)                                  # bundle rebuilt
    assert any("sha256" in e for e in R.check(D))


def test_check_requires_every_sleeve_covered_and_citations():
    _prepare()
    bad = GOOD_BEAR.replace("### B4 [wheel] [luck]\n"
                            "wheel_bot_trades.csv has 0 rows; +0.2% is idle "
                            "cash drift.\n", "")
    bad = bad.replace("3 daily returns in daily_equity.csv; Sharpe on n=3 "
                      "is noise.", "it is luck.")
    _save_bear(bad)
    errs = R.check(D)
    assert any("wheel" in e and "no bear point" in e for e in errs)
    assert any("B1" in e and "cite" in e for e in errs)


def test_bear_case_rejects_unknown_tags():
    _prepare()
    _save_bear(GOOD_BEAR.replace("[luck]\n3 daily", "[vibes]\n3 daily"))
    assert any("B1" in e and "tag" in e for e in R.check(D))


def test_scaffold_does_not_overwrite():
    _prepare()
    _save_bear()
    R.scaffold(D)
    _answer_all()
    with pytest.raises(FileExistsError):
        R.scaffold(D)


def test_agent_definition_is_isolated():
    txt = (ROOT / ".claude" / "agents" / "bear-case.md").read_text()
    front = txt.split("---")[1]
    tools = [t.strip() for t in
             front.split("tools:")[1].splitlines()[0].split(",")]
    assert sorted(tools) == ["Read", "Write"]       # no Bash/Grep/Glob
    assert "bear_input_" in txt and "ONLY" in txt

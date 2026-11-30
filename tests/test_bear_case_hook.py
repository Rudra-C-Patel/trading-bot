"""PreToolUse hook that confines the bear-case subagent to its bundle.
Runs the real hook script as Claude Code does: JSON on stdin, exit 2 =
blocked."""

import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "bear_case_read_guard.py"


@pytest.fixture
def proj(tmp_path):
    (tmp_path / "reviews").mkdir()
    (tmp_path / "reviews" / "bear_input_2026-12-04.md").write_text("bundle")
    (tmp_path / "reviews" / "bear_case_2026-11-27.md").write_text("old")
    (tmp_path / "reviews" / "weekly_review_2026-11-27.md").write_text("x")
    (tmp_path / "portfolio").mkdir()
    (tmp_path / "portfolio" / "signals.py").write_text("RULE = 1")
    return tmp_path


def run(proj, tool, tool_input, agent="bear-case", raw=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool,
               "tool_input": tool_input, "cwd": str(proj),
               "session_id": "t"}
    if agent is not None:
        payload["agent_type"] = agent
        payload["agent_id"] = "a1"
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(proj)}
    return subprocess.run([sys.executable, str(HOOK)],
                          input=raw if raw is not None else json.dumps(payload),
                          capture_output=True, text=True, env=env)


def read(proj, path, **kw):
    return run(proj, "Read", {"file_path": str(path)}, **kw)


def test_bundle_read_allowed(proj):
    r = read(proj, proj / "reviews" / "bear_input_2026-12-04.md")
    assert r.returncode == 0, r.stderr
    r = read(proj, "reviews/bear_input_2026-12-04.md")      # relative
    assert r.returncode == 0, r.stderr


def test_strategy_code_read_blocked(proj):
    r = read(proj, proj / "portfolio" / "signals.py")
    assert r.returncode == 2
    assert "denied" in r.stderr


@pytest.mark.parametrize("name", ["bear_case_2026-11-27.md",
                                  "weekly_review_2026-11-27.md",
                                  "results_2026-12-04.md",
                                  "bear_input_latest.md",
                                  "bear_input_2026-12-04.md.bak"])
def test_other_review_files_blocked(proj, name):
    assert read(proj, proj / "reviews" / name).returncode == 2


def test_traversal_and_symlink_blocked(proj):
    sneaky = proj / "reviews" / ".." / "portfolio" / "signals.py"
    assert read(proj, sneaky).returncode == 2
    link = proj / "reviews" / "bear_input_2026-12-05.md"
    link.symlink_to(proj / "portfolio" / "signals.py")
    assert read(proj, link).returncode == 2
    # a bundle-named file outside reviews/ is not the bundle
    (proj / "portfolio" / "bear_input_2026-12-04.md").write_text("x")
    assert read(proj, proj / "portfolio" /
                "bear_input_2026-12-04.md").returncode == 2


def test_missing_bundle_and_empty_path_blocked(proj):
    assert read(proj, proj / "reviews" /
                "bear_input_2030-01-01.md").returncode == 2
    assert run(proj, "Read", {}).returncode == 2


@pytest.mark.parametrize("tool,inp", [
    ("Grep", {"pattern": "RULE", "path": "."}),
    ("Glob", {"pattern": "**/*.py"}),
    ("Bash", {"command": "cat portfolio/signals.py"}),
    ("NotebookRead", {"notebook_path": "x.ipynb"}),
])
def test_other_tools_blocked_for_bear_case(proj, tool, inp):
    assert run(proj, tool, inp).returncode == 2


def test_write_passes_through(proj):
    r = run(proj, "Write", {"file_path": str(proj / "reviews" /
                                             "bear_case_2026-12-04.md"),
                            "content": "x"})
    assert r.returncode == 0


def test_other_agents_and_main_thread_unaffected(proj):
    code = proj / "portfolio" / "signals.py"
    assert read(proj, code, agent=None).returncode == 0
    assert read(proj, code, agent="general-purpose").returncode == 0
    assert run(proj, "Bash", {"command": "ls"}, agent=None).returncode == 0


def test_malformed_input_fails_closed_for_bear_case(proj):
    assert run(proj, "Read", {}, raw='{"agent_type": "bear-case", ').returncode == 2
    assert run(proj, "Read", {}, raw="not json").returncode == 0


def test_hook_is_wired_in_project_settings():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text())
    entries = s["hooks"]["PreToolUse"]
    hit = [e for e in entries
           if any("bear_case_read_guard.py" in h["command"]
                  for h in e["hooks"])]
    assert hit, "guard not registered"
    matcher = hit[0]["matcher"].split("|")
    for tool in ("Read", "Grep", "Glob", "Bash"):
        assert tool in matcher

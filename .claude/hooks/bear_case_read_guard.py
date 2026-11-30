#!/usr/bin/env python3
"""PreToolUse hook: confine the `bear-case` subagent to its results bundle.

Wired in .claude/settings.json. Claude Code passes the hook input as JSON on
stdin; `agent_type` is present when the call comes from a subagent. For any
other agent (or the main thread) this hook is a no-op.

For agent_type == "bear-case":
  Read  -> allowed only for <project>/reviews/bear_input_YYYY-MM-DD.md
           (resolved through symlinks and `..`, must be a regular file)
  Write -> passed through (the agent writes its bear_case file)
  any other tool -> blocked
Blocking = exit code 2 with the reason on stderr. Malformed input for the
bear-case agent fails closed.
"""
import json
import os
import re
import sys

AGENT = "bear-case"
BUNDLE = re.compile(r"bear_input_\d{4}-\d{2}-\d{2}\.md")


def block(msg: str):
    print(f"bear-case isolation: {msg}", file=sys.stderr)
    sys.exit(2)


def allowed_read(path: str, project: str) -> bool:
    if not path:
        return False
    if not os.path.isabs(path):
        path = os.path.join(project, path)
    real = os.path.realpath(path)
    reviews = os.path.realpath(os.path.join(project, "reviews"))
    return (os.path.dirname(real) == reviews
            and BUNDLE.fullmatch(os.path.basename(real)) is not None
            and os.path.isfile(real))


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw)
    except ValueError:
        if '"bear-case"' in raw:
            block("unparseable hook input")
        return
    if data.get("agent_type") != AGENT:
        return
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    project = (os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd")
               or os.getcwd())
    if tool == "Write":
        return
    if tool == "Read":
        p = inp.get("file_path", "")
        if allowed_read(p, project):
            return
        block(f"read of {p!r} denied; only reviews/bear_input_<date>.md "
              "may be read")
    block(f"tool {tool!r} is not allowed for the bear-case agent")


if __name__ == "__main__":
    main()

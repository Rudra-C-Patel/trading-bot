---
name: weekly-review
description: Weekly review of the paper portfolio with an adversarial bear-case subagent. Use when asked for the weekly review, a weekly check of the paper sleeves, or a bear case.
---

# Weekly review (paper only)

Reads logs, writes `reviews/`. Never places orders, never changes a rule in
`portfolio/settings.py` or `PAPER_PLAN_2026-11.md`, never proposes a new
strategy. A rule change is a new pre-registered test and is the owner's call.

`D` = the review date (YYYY-MM-DD, default today). Use `.venv/bin/python`.

1. **Results.** `git pull` so `logs/` matches what the GitHub Actions bot
   committed, then `python -m portfolio.review prepare --date D`. It writes
   `reviews/results_D.md` (mechanical stats) and
   `reviews/bear_input_D.md` (results files verbatim) and prints the
   bundle's sha256.

2. **Bear case — do this before reading results or forming any view.**
   Spawn the `bear-case` subagent (Agent tool, `subagent_type: "bear-case"`)
   with exactly this prompt and nothing else (no summary, no context, no
   opinion of yours):

   > Bundle: reviews/bear_input_D.md (sha256 <hash>). Write
   > reviews/bear_case_D.md.

   Do not edit the bear case it writes. The PreToolUse hook
   `.claude/hooks/bear_case_read_guard.py` blocks any read outside
   `reviews/bear_input_*.md`; if it reports a blocked read, the bear case
   is still valid (the read never happened).

3. **Scaffold.** `python -m portfolio.review scaffold --date D` creates
   `reviews/weekly_review_D.md` with one `### B<n> -- TODO` stub per bear
   point.

4. **Answer every point.** Replace each stub heading verdict with one of
   `Accepted | Partly accepted | Rebutted | Open` and write the reason,
   citing numbers from `results_D.md` or the logs. Rebuttals need evidence,
   not reassurance; "Open" says what data or date would settle it (e.g. the
   2027-05-30 gate). Fill in `## Summary` (state per sleeve, execution
   hygiene, anything that needs the owner).

5. **Gate.** `python -m portfolio.review check --date D` must print
   `OK`. Until it does, the review is not done.

6. Commit `reviews/*_D.md` (results, bear_input, bear_case, weekly_review).

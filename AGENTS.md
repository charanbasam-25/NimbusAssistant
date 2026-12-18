# Working on Nimbus

- Check docs/OPEN_ISSUES.md before starting; tick items when fixed.
- For “continue” requests, start with the opening summary and **Next step** in `docs/HANDOFF.md`. For a specific request, start with the relevant code or test.
- Search `docs/PROJECT_LOG.md` by topic when a past decision matters. Open individual reports or trace rows only when they answer a question about the current task.
- Use focused tests and saved traces while iterating. For retrieval-only changes, run retrieval and access checks locally. Use hosted generation when the result depends on what the model answers.
- Keep evaluation questions, labels and review provenance intact. Record suspected label errors for review.
- At a milestone, update the handoff with the outcome and next step. Add brief bullets to the project log explaining what changed, why, and how it was verified. Link the detailed evidence once.

## V2 workflow

- Keep v2 work in the v2 checkout on `codex/nimbus-v2`. Treat `main` and the capstone checkout as read-only.
- Update `docs/HANDOFF.md` before finishing implementation work. Record verified results, blockers, and the next step.
- Commit and push verified v2 work as it completes, or group related changes into one batch. Stage only files that belong to the task. Follow any explicit request to hold a commit or push.
- Keep routine summaries focused on results and blockers. Include model suggestions or capstone reference checks only when requested or directly relevant.

## Limit tool output

- Start with a targeted search, such as `rg -n -m 10 'takeover' docs/PROJECT_LOG.md`. Read only the relevant lines. For large evidence JSON, traces, and judge inputs, use a local script to print the specific fields or rows needed. Claude Code's project read rules can also limit built-in search, so use bounded shell output for these files where permitted.
- Run focused tests with `pytest -q` while iterating. Run the full relevant suite once at the end when needed. For long output, use `(set -o pipefail; pytest -q 2>&1 | tail -n 20)` so test failures still return a failing exit status.
- Keep other long command output scoped with filters, `head`, or `tail`. Delegate broad searches to a search subagent when available and request only the relevant paths and short findings.

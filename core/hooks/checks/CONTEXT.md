# checks
> Standalone blocking checks for commits and edits.

Parse write-gate stdin only via `write_payload.py`. Read numeric caps with `../file_law.py`'s `load_limits()` from `../limits.env`.
Tests live in `core/tools/test/workspace/gates/checks/` and `core/tools/test/law/`.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `check-duplication.py` | `main` | Pre-commit duplication gate — jscpd over the repo; blocks when a clone involves a staged file. No baseline: touching a file with a legacy clone means extracting it now (ROADMAP-verify.md W2). |
| `citation-gate.py` | `citation_exempt_paths`, `staged_files`, `citation_hits`, `limit_exempt_paths`, `limit_hits` | Level 0: a roadmap item number is not a citable identifier outside the roadmap family. |
| `first-line-gate.py` | — | PreToolUse, capability write — a new file must open by saying what it is. |
| `heredoc-gate.py` | `targets`, `body_writes`, `in_workspace`, `candidates`, `written_paths` | PreToolUse: Bash — a shell heredoc that writes a workspace file meets none of the file gates. |
| `issues-gate.py` | `bug_ids`, `fixed_ids`, `repo_root`, `has_spec`, `main` | PreToolUse: Edit|Write on ISSUES.md — the FIXED gate requiring a matching `*b<N>[_-]*` regression spec. |
| `line_counts.py` | `report`, `main` | The line-count gate: warn and block on authored lines, at the two numbers limits.env declares. |
| `lut-redirect.py` | `planning_doc`, `more_lines`, `read_detail`, `grep_paths`, `broad_target` | PreToolUse — point broad searches and reads to the workspace lookup tables. |
| `orchestrate-reminder.py` | `bump`, `ask_call`, `active_step`, `mark_banner`, `banner` | PreToolUse delegation banner and PostToolUse inline-call reminders. |
| `plan-gate.py` | `has_active_plan_or_waiver`, `main` | PreToolUse — block paid delegate/ask and native subagent calls without a recent active ask plan or waiver; ask read passes. |
| `retired-gate.py` | `main` | PostToolUse, capability `write` — a retired token reaches the agent at the edit, not at the close. |
| `size-gate.py` | — | PreToolUse, capability write — refuse a write that would put an authored code file over the cap. |
| `type-gate.py` | `check_name`, `failures_for`, `main` | Level 0 gate (core/SCHEMA.md § The .md type system): staged files must match a known .md type/shape, sit where allowed, carry a routing description, and never hand-list files in CONTEXT.md. Zero-token. |
| `web-retry.py` | `kinds`, `response_text`, `main` | PostToolUse, capability `shell` — a web fetch that failed once is a lead, not a verdict. |
| `write_payload.py` | `block`, `target`, `written_size` | What every write gate needs from its stdin: which file is being written, and how big it would get. |
<!-- routing:end -->

# session
> Session lifecycle: start, prune, precompact wipe, and the SessionStart reminders.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `close-report.py` | `main` | Stop — hand Lucas the close report that roundup armed, on the one channel the model never reads. |
| `compact-keeper.py` | `window`, `plan`, `before`, `after`, `main` | PostToolUse, SessionStart — save the state before an autocompaction, and pick the next step up after it. |
| `context-meter.py` | `state_file`, `announced`, `mark`, `compacted_state_file`, `announced_compaction` | UserPromptSubmit — announce context and Neon turn thresholds once per session. |
| `downloads.py` | `folders`, `recent`, `report`, `main` | UserPromptSubmit — when the prompt says "baixei", name the files that just landed. |
| `mirror-heal.py` | `heal_skills`, `report_permissions`, `main` | SessionStart — regenerate the generated content that a `git pull` cannot bring with it, and report the generated content that must NOT regenerate itself. |
| `notify.py` | `last_sent`, `mark`, `muted`, `line`, `tell` | Notification, PreCompact — tell Lucas out of band when the session stopped needing a keyboard and started needing him. |
| `precompact-wipe.py` | `main` | PreCompact — wipe this session's CONTEXT.md and interface markers so both chains re-read after compaction. |
| `reminders.py` | `read_body`, `count_entries`, `inbox`, `compass`, `roadmap` | SessionStart — emit soft reminders in one voice (inbox, compass, publish, memory, outbox). |
| `session-prune.py` | `stale`, `leftovers`, `sweep`, `main` | SessionStart — expire local session stores and leftovers. See code/ROADMAP-verify.md W1. Markers survive reboot in session_state and need this hook for expiry. System temp can be tmpfs: a leak there costs the worker RAM (2026-11-27). |
| `start-session.sh` | — | Neutral session-start entrypoint |
| `statusline.py` | `remembered`, `remember`, `bar`, `line`, `main` | the context window as a line that is always on screen, and the trend across it. |
| `transcript.py` | `find`, `turn_summary`, `last_context`, `context_limit`, `is_compacted` | Locate a session transcript and read its context, compaction status, and assistant turns. |
| `turn.py` | `main` | UserPromptSubmit: stamp each prompt for the write and spend approval gates |
<!-- routing:end -->

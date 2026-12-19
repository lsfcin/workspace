# close
> What a session close writes, and what it does with each artifact afterwards.

Imported by `../roundup` (explicit args, no shared shell state; `regenerate` receives pre-write `clean` flag). **Commits nothing**: outputs land in `outputs/state/`, never git (`core/hooks/git/SPECS.md` § Close).

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `agora.py` | `roadmaps`, `defined`, `has_agora`, `agora`, `issue_ids` | Read a repository's current ROADMAP priorities and check its handoff pointers. |
| `cleanup.py` | `plan_diff`, `drafts_sweep`, `cleanup` | Session-close deterministic helpers: zero-token plan diff calibration and orphan/temp cleanup. |
| `context_score.py` | `grade`, `peak_input`, `codex_family`, `claude_children`, `format_report` | Automated end-of-session scores from recorded peak input windows. |
| `determinism-roi` | — | zero-token deterministic ROI, rework, soaking, and 7d worker-mix report. |
| `determinism_report.py` | `summarize_fires`, `summarize_rework`, `summarize_worker_mix`, `build_report`, `format_report` | Zero-token deterministic ROI, rework proxy, soaking, and 7d worker-mix report. |
| `handoff.py` | `name_of`, `identity`, `records`, `started`, `transcript` | Repository handoffs: names and edit counts come from local records, never a model. |
| `report.py` | `marker`, `arm`, `missing`, `render`, `deliver` | The close report: what a session cost and what it left, shown to Lucas and never to the model. |
| `soaking.py` | `default_fires_path`, `register`, `record_fire`, `parse_soaking_tags`, `audit` | Track the real sessions that exercise shipped ROADMAP items. |
<!-- routing:end -->

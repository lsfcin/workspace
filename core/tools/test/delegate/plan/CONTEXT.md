# plan
> Unit tests for delegate pool pacing, deterministic ask plan/run, and zero-token plan --diff calibration.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `hardening/test_quota_routing.py` | `rows`, `pools`, `pick` | Quota-aware ranking, worker alias for pin, and auto-exclusion of 0%-ok workers in plan_route. |
| `hardening/test_render_ux.py` | — | Tests for the compact plan-diff table and aligned quota bars. |
| `hardening/test_session_isolation.py` | — | Plans from concurrent sessions stay apart. |
| `test_contract_builder.py` | — | Tests deterministic contract builder (role, skills, verify/criteria/example, --emit). |
| `test_contract_validation.py` | — | Regression tests for contract validation, headerless guard, --validate, and /orchestrate size. |
| `test_plan_diff.py` | `logged`, `change_route` | Deterministic orchestration and quota pacing, with all state under tmp_path. |
| `test_plan_diff_render.py` | — | Orchestration diff table, roundup cleanup, and quota thermometer rendering tests. |
| `test_plan_ops_honesty.py` | `extreme_routes` | Honest reroute/record validation and pool/verify edge tests. |
| `test_plan_pool.py` | `route`, `step`, `make_plan`, `benchmark` | Deterministic orchestration and quota pacing, with all state under tmp_path. |
| `test_plan_routing_fixes.py` | — | Regression tests for plan.py parent exclusion, medium work preference, and benchmarks.txt staleness. |
| `test_plan_ux_audit.py` | `close_report` | tests for compact <=8ch UX table, score auto-rating/penalties, and --waive. |
| `test_quota_local.py` | — | Zero-token local quota readers (Codex JSONL, Claude statusLine) and quota_log.tsv tests. |
| `test_read_route.py` | `read_env` | Tests for plan-free read-only `ask read` router (`read_route.py` and `ask` dispatch). |
| `test_router_capabilities.py` | — | Regression tests for capability-based routing, work validation, escalation, pinning, and estimates. |
| `test_single_responsibility.py` | — | Tests single-responsibility write_paths cap (<=5 unless allow_multi_write) in plan.py and delegation.py. |
| `test_small_model_routing.py` | — | Tests for quote-anchored routing of small (level low) models and the quoter role. |
| `test_worker_oom_ram.py` | — | Regression tests for dynamic RAM limits in worker_guard.py and OOM/SIGTERM diagnostics in workers.py. |
<!-- routing:end -->

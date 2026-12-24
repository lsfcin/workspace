# delegate
> Cross-vendor delegation through answer and artifact contracts.

Use `return: answer` for reads and `return: artifact` for writes. The isolated copy runs `checks` and returns only `write_paths` on success. On failure inspect the reported `kept:` copy.
Try free routes first. `--score` reads history and `--rate ROW -1` records failure. See [the harness spec](SPECS.md) for panel usage and traps; worker roles live in `core/roles/`. Run `core/tools/test/delegate/` for contract changes.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `SPECS.md` | — | How a worker runs on another harness, and the traps each call has. |
| `ask` | — | Delegate to another vendor by prompt, contract or saved plan. |
| `contract_check.py` | `workspace_path`, `require_checks`, `material`, `looks_like_contract`, `check_contract` | Offline contract validation and headerless-contract guard for delegate/ask. |
| `critic.py` | `needs_critic`, `critic_rows`, `critic_verdict`, `critic_prompt`, `critique` | cross-vendor pre-bring() review on the isolated sandbox copy: choose reviewers, parse strict verdicts, and verify the critic never mutates the copy or real tree. |
| `delegation.py` | `is_contract`, `load_roles`, `resolve_skill`, `render_contract`, `sections` | delegation contract text: parse, validate, build prompts, and read/flag/cut replies. Pure: no call, no disk write. |
| `orchestration-ranking.md` | — | Prioritized synthesis of WOS measurements and external references for high-quality, low-quota-burn orchestration (<60k target / 140k hard). |
| `plan.py` | `graph`, `build_plan`, `task_spec`, `run_plan`, `diff_plan` | plan, execute and calibrate delegation from local tables. |
| `plan_ops.py` | `save_plan`, `current_session_id`, `load_plan`, `locked_plan`, `runs` | Manage saved plan state. |
| `plan_render.py` | `format_tok`, `format_eta`, `context_band`, `format_run_strip`, `format_plan` | compact markdown rendering for delegation plans. |
| `plan_route.py` | `routing_inputs`, `recent_stats`, `RoutingContext`, `routing_context`, `extreme` | capability filtering, ranking, escalation, pinning, and base estimates for plan.py. |
| `pool.py` | `utc`, `read_table`, `benchmark_warnings`, `save_text`, `append_run` | Quota snapshots and the measured inputs to routing and calibration. |
| `produce.py` | `caller_harness`, `ladder`, `produced`, `report` | Each route gets its own copy and retries with the wrapper's evidence in Last Failure. The orchestrator reads only the report to limit context cost (core/experiments/output-cost.md). |
| `quota.py` | `parse_reset`, `parse_snapshot`, `sample_agy`, `sample_codex`, `sample_claude_statusline` | Live 5h and weekly quota sampler into pools.tsv. |
| `read_route.py` | `build_read_step`, `select_route`, `cli` | plan-free read-only delegation router for `ask read`. |
| `sandbox.py` | `environment`, `worker_env`, `owner`, `make`, `snapshot` | Isolated git copies for worker edits and checks. |
| `score.py` | `rate`, `scoreboard`, `auto_rate`, `penalties` | record verdicts in the delegation log and summarize recent results by worker and work. |
| `spend_gate.py` | `SpendStop`, `live`, `reset`, `guarded`, `watch` | Approve one extreme worker call against its payload and watched files. |
<!-- routing:end -->

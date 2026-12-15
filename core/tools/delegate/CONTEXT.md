# delegate
> Cross-vendor delegation through answer and artifact contracts.

Use `return: answer` for reads and `return: artifact` for writes. The isolated copy runs `checks` and returns only `write_paths` on success. On failure inspect the reported `kept:` copy.
Try free routes first. `--score` reads history and `--rate ROW -1` records failure. See [the harness spec](../../agents/SPECS.md) for panel usage and traps. Run `core/tools/test/delegate/` for contract changes.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `ask` | — | Delegate to another vendor by prompt, contract or saved plan. |
| `critic.py` | `needs_critic`, `critic_rows`, `critic_verdict`, `critic_prompt`, `critique` | cross-vendor pre-bring() review on the isolated sandbox copy: choose reviewers, parse strict verdicts, and verify the critic never mutates the copy or real tree. |
| `delegation.py` | `is_contract`, `sections`, `parse`, `validate`, `bundle` | the delegation contract as text: read one, refuse what this version cannot keep, build the worker's prompt from it, and read, flag and cut what came back. Pure: no call, no disk write. |
| `orchestration-ranking.md` | — | Prioritized synthesis of WOS measurements and external references for high-quality, low-quota-burn orchestration (<100k target / 130k hard). |
| `plan.py` | `graph`, `workspace_path`, `material`, `trusted`, `choose` | plan, execute and calibrate delegation from local tables. |
| `plan_render.py` | `format_tok`, `format_eta`, `format_plan` | compact markdown rendering for delegation plans. |
| `pool.py` | `utc`, `read_table`, `benchmark_warnings`, `save_text`, `append_run` | Quota snapshots and the measured inputs to routing and calibration. |
| `produce.py` | `caller_harness`, `ladder`, `produced`, `report` | the artifact mode: pick the route ladder, run each route in its own copy, hold it to the contract's checks, retry with the evidence, and hand the orchestrator a report instead of the files. |
| `quota.py` | `parse_reset`, `parse_snapshot`, `sample_agy`, `sample_all`, `update_pools` | Live 5h and weekly quota sampler into pools.tsv. |
| `roles.txt` | — | Worker roles and stable pre-prompts read by `core/tools/delegate/ask` (head prefix-cached per provider). |
| `sandbox.py` | `environment`, `worker_env`, `owner`, `make`, `snapshot` | Isolated git copies for worker edits and checks. |
| `score.py` | `rate`, `scoreboard`, `auto_rate`, `penalties` | record verdicts in the delegation log and summarize recent results by worker and work. |
<!-- routing:end -->

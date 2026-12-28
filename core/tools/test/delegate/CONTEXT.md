# delegate
> T1 unit tests for the delegate tool. Every model is faked: no network, no quota.

<!-- routing:start -->
## Routing

| Subdirectory | Description |
|--------------|-------------|
| `plan/` | Unit tests for delegate pool pacing, deterministic ask plan/run, and zero-token plan --diff calibration. |
| `spend/` | T1 unit and end-to-end stub tests for `spend_gate.py` (`1 CODE = 1 call`) and its `delegate/ask` integration. |

| File | API | Description |
|------|-----|-------------|
| `cnpq/test_cnpq_compliance.py` | `cli`, `no_dispatch`, `assert_blocked` | Portaria CNPq 3.004/2026 compliance tests for delegate and research flows. |
| `cnpq/test_produce_payload_guard.py` | — | Unit tests for ConfidentialPayload handling in delegate/produce.py. |
| `produce_helpers.py` | `root`, `run_produce`, `critic_routes` | Shared fixtures and helpers for artifact-mode delegate tests (`test_produce.py`, `test_critic*.py`). |
| `sandbox/test_ignored_paths.py` | `root`, `copy` | T1 delegate sandbox: declared git-ignored paths reach the copy, and changes to ignored files are seen, judged and brought back. |
| `sandbox/test_sandbox_gitwrap.py` | — | Sandbox copy's git wrapper must satisfy the branch lock; the real tree must not be loosened. |
| `test_b20261120_classify_reads_answer_as_quota.py` | — | T1 regression b20261120-classify-reads-answer-as-quota: a clean, long answer that talks about quota or login is an answer, not a spent quota. |
| `test_b20261124_worker_outlives_caller.py` | `fake` | T1 regression b20261124-worker-outlives-caller: a worker and everything it spawned die with its caller or at its deadline, and no worker starts when the machine has no memory to give it. |
| `test_b20261202_artifact_reaches_nested_repo.py` | `root` | T1 regression b20261202-artifact-nested-repo: an artifact whose write_paths sit in a nested repo is made, checked and brought back in that repo, and one contract never spans two repos. |
| `test_b20261203_opencode_sandbox_escape.py` | — | T1 regression b20261203-opencode-sandbox-escape: opencode runs with the copy as its cwd, project config loading disabled, and a wos agent whose permissions deny edits (read) and external directories (both); produce() rejects any write into… |
| `test_b20261203_parallel_runs_not_escape.py` | `repo` | T1 regression b20261203-parallel-runs-not-escape: a commit, or another delegate run's bring(), while a worker runs is not that worker's sandbox escape; a real write outside the copy still is, and the copy is kept. |
| `test_catalog.py` | `unknown_models` | T0 worker catalog: models.txt, workers.txt, delegate/SPECS.md, wos/levels, and craft/routing.md agree on model routing, and quota misses cool down. |
| `test_critic.py` | — | T1 delegate critic: cross-vendor pre-bring() review, rejection retry, tamper detection, and fail-closed verdicts. |
| `test_critic_edges.py` | — | T1 delegate critic edges: diff truncation visibility, fail-closed outages, explicit auto-skip, and contract validation. |
| `test_delegate.py` | `fake_worker` | T1 delegate/ask: a spent quota or a broken call falls to the next model, the first verdict wins, none at all stops with every reason, and a debate never gives two roles to one vendor. Models faked. |
| `test_delegation.py` | — | T1 delegate contract: frontmatter parsing, read-only v0 guards, bounded context, and return cutting. |
| `test_pool_routing.py` | `fill_pool` | Pool-aware chain(), busy exit classification, and rolling 24h --list tests. |
| `test_pools_active.py` | `state`, `put_record` | Active-worker pool locks (PID, start_time), reaping, and cap=2/pool tests. |
| `test_produce.py` | — | T1 delegate produce: Artifact contracts restrict writes and publish checked changes after retries or escalation. |
| `test_score.py` | `log` | T1 delegate score: score failed routes and orchestrator verdicts from a temporary delegation log. |
| `workers/test_worker_tokens.py` | — | T1 real token counts: claude and codex report (tokens, cached), record() stores them in cols 8-9, pool.worker_calls() reads col 8. CLIs faked. |
<!-- routing:end -->

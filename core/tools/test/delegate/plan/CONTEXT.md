# plan
> Unit tests for delegate pool pacing, deterministic ask plan/run, and zero-token plan --diff calibration.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `test_plan_diff.py` | `logged` | Deterministic orchestration and quota pacing, with all state under tmp_path. |
| `test_plan_pool.py` | `route`, `step`, `make_plan`, `benchmark` | Deterministic orchestration and quota pacing, with all state under tmp_path. |
| `test_plan_routing_fixes.py` | — | Regression tests for plan.py parent exclusion, medium work preference, and benchmarks.txt staleness. |
<!-- routing:end -->

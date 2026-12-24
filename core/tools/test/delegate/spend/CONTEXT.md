# spend
> T1 unit and end-to-end stub tests for `spend_gate.py` (`1 CODE = 1 call`) and its `delegate/ask` integration.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `test_spend_gate.py` | `isolated`, `result`, `charge`, `refused`, `mint` | Exercise spend approval with local state and a stub worker. |
| `test_spend_gate_e2e.py` | `cli` | Run the ask entrypoint with real approval and artifact checks, using a local Claude stub. |
<!-- routing:end -->

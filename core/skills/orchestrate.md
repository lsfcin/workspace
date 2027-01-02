---
name: orchestrate
description: >
  Load first on any multi-step (>2 steps) or handoff task before reading files or running commands inline;
  <=60k orchestrator (140k hard), <=75k worker, narrow contracts & cross-vendor checks.
---

# /orchestrate

Maximize quality, minimize provider-limit burn (wall-clock secondary).

## Where things live
- `core/roles/` — unified role pre-prompts (`WHO` + epistemic boundary) for `delegate/ask` and generated `.claude/agents/` stubs (`wos/levels`).
- `.claude/agents/` — generated harness stubs (`core/tools/wos/levels`); never edit by hand.
- `core/tools/delegate/orchestration-ranking.md` — durable routing/benchmark ranking (Level 3, read only if needed).

## Use vs skip
- **Use**: multi-file edits, >10 tool calls, heavy search/log analysis, >1 independent subtask.
- **Skip**: <=2 steps — run inline.

## Context budgets
- Orchestrator: target **60k**, hard **140k**; 80k average, 100k bad, 120k poor. `context-meter.py` announces the bands on prompt submit; `ask run` prints a compact strip and the PreToolUse banner repeats plan/band/budget only when needed. Do not paste a scoring prompt every turn — repeated prose burns the very context it guards.
- Worker: target **<=75k**, hard 100k (`budget_tokens: 75000`); worker returns `status: split` if scope balloons.
- `neon`: also cap at **35–40 turns**; orchestrate from `hydrogen`, prefer `neon-medium`, delegate edits to `sol` / `hydrogen` / `sonnet-agy`.

## APIV: Align → Plan → Implement → Verify

**Align** (2–3 lines): restate goal, constraints, acceptance oracle. Push back on ambiguous goals.

**Plan**
- After `handoff --take`, do not orient inline (no `ROADMAP*`, `ISSUES.md`, `INBOX.md`, `experiments/*`, source; only a <150-line file or surgical range). Delegate to 1 read-only `gatherer` returning a `<=1.5k` tok digest with `file:line`.
- `core/run tools/delegate/ask --list` for live availability, then `core/run tools/delegate/ask plan <spec.json>` and **always print the compact orchestration table** verbatim. Reprint a saved table with `ask plan <plan_id>`. Run with `ask run --task "..."` / `ask run <plan_id> [step]` (each prints a compact plan/step/budget strip), and use `ask plan --reroute` / `--record` on fallback. `plan-gate.py` blocks `delegate/ask` and native subagents without an active plan or waiver; waive only via `ask plan --waive "<reason>"` after asking Lucas.
- Presets: `code-artifact`, `research-3lane`, `triage-batch`, `plan-review`, `hierarchical-read` (read-only, depth<=2), `custom`.
- Judgment: scripts first (0 tok) → free/small models for quote-anchored `gatherer`/`triage` → paid medium (`sol`, `hydrogen`, `sonnet-agy`) for coupled `coder`/deep `critic`. Tag each step Deterministic / Probabilistic / Human gate.

**Implement**
- Orchestrator stays blind to raw bulk: digest `<=400` words; edits via `ask <contract>` (`return: artifact`).
- Contract: 1 cohesive responsibility, `<=5` `write_paths` (enforced by `plan.py`/`delegation.py` unless `allow_multi_write: true`), surgical `read_paths`, `checks:` written upfront, `budget_tokens: 75000`. Use deterministic builder `ask run --task ... --role ... [--skills ...] [--verify ...] [--criteria ...] [--example ...] [--emit]`.
- RAM per worker: 3 GB (codex 4). Browser or render checks die as `route: … signal`: launch with `WOS_WORKER_MEM_MB=6144`.
- Concurrency: **1 active worker per vendor** (Lucas, 2026-12-31: it paces the quotas; the tool itself refuses a third in a pool with exit 75); while a worker of the orchestrator's own vendor runs, the orchestrator waits; different vendors in parallel only for disjoint `write_paths`, then run an integrated check. Async workers = harness background tasks, never shell `&`. Native AGY: `Model="flash_lite"`, max 1.
- Prefer a different provider than the orchestrator on ties. **No auto-routing to extreme-cost models** (`gpt-6.2-astra`, `fable`/Opus-max) without explicit user OK.
- Confidentiality: no secrets, LGPD data, or confidential proposals/reviews to external/free workers (`core/tools/secret_law.py`).

**Verify**
- Wrapper/orchestrator runs `checks`; worker never edits its own checks; self-report never counts.
- Require `Assumptions`, `Unverified`, `Left untouched`. Any non-empty → fresh cross-vendor `critic` (`--skip-vendor <author_vendor>`) on contract + diff + check output. If `critic` rejects: `git restore -- <paths>` before retry.
- Retry `<=2`, only with new external signal (`## Last Failure`); escalate cheap → strong → orchestrator. Never rescue by reading its files inline.
- Log failures: `core/run tools/delegate/ask --rate <row> -1 "[HALLUCINATED-PATH] ..."`.
- `/roundup` runs `ask plan --diff --apply-calibration`; propose `core/roles/`/`/orchestrate`/`orchestration-ranking.md` edits only on `[DEMOTE]`/`[ROLE-GAP]`/recurring drift.
- Worker replies entering the orchestrator: `<=400` words / `<=1.5k` tok, pointer to full file.

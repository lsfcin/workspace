---
name: orchestrate
description: >
  Load first on any multi-step (>2 steps) or handoff task before reading files or running commands inline;
  <=100k orchestrator (130k hard), <=75k worker, narrow contracts & cross-vendor checks.
---

# /orchestrate

> Maximize quality and minimize provider-limit burn (wall-clock time is secondary).
> Durable reference ranking: [core/tools/delegate/orchestration-ranking.md](../tools/delegate/orchestration-ranking.md).

## When to use (and when to skip)

- **Use** for multi-file edits, >10 tool calls, heavy search/log analysis, or >1 independent subtask.
- **Skip** for quick 1–2 step tasks — inline execution beats delegation overhead there.

## Context budgets (operational targets)

| Role | Inevitable base | Healthy target | Hard limit | Action at threshold |
|------|-----------------|----------------|------------|---------------------|
| Orchestrator | ~11–32k | **<=100k** | **130k** | `75k`: stop direct reads, delegate rest · `95k`: judge if <=130k closes a solid milestone, then full `/roundup` (`core/skills/roundup.md` Phases 1–5 + `handoff --write`, not just the git script) · `130k`: stop new work, full `/roundup` now |
| Subagent / worker | ~18–25k | **<=75k** | **100k** | Slice contracts narrow so workers never need >75k; return `status: split` if scope balloons |

> **Turn cap:** on `neon` also cap the orchestrator at **35–40 turns** (cache reads grow O(T²)). Orchestrate routine coding from `hydrogen`, and prefer **`neon-medium`** over `neon-high` for complex orchestration (unless deep reasoning justifies `high`), delegating edits to `sol` / `hydrogen` / `sonnet-agy`.

> **Honesty rule:** `context-meter.py` fires on `UserPromptSubmit`, not mid-turn. Discipline inside a turn comes from the rules below, not from hoping a hook stops you mid-batch.

## APIV Protocol (Align → Plan → Implement → Verify)

### 1. Align (2–3 lines)
Restate the user's goal, constraints, and acceptance oracle in your own words before planning. Proceed once aligned (avoid sycophantic agreement on ambiguous goals).

### 2. Plan (compact orchestration map + presets)
- **Plan-by-orchestration (no inline orientation bulk):** after `handoff --take`, do **not** read `ROADMAP*`, `ISSUES.md`, `INBOX.md`, `experiments/*`, or source files inline to orient (only a single `<150`-line file or surgical line range). Delegate initial orientation to 1 cheap read-only `gatherer`/`research` subagent returning a `<=1.5k` tok digest with `file:line` pointers (pre-plan target: `<=35k` tok).
- Check live availability first (`core/run tools/delegate/ask --list`) to skip cooling/busy routes, then emit a minimal orchestration map (~80–150 tokens) before reading source files:

```text
preset: code-artifact | research-3lane | triage-batch | plan-review | hierarchical-read | custom
depth: 1 (default; subagent returns `status: split` for root to re-orchestrate; `hierarchical-read` allows depth<=2 read-only, max_children<=3)
S1: in[contract+read_paths] -> sol [coder|gpt-6.2-sol] -> out[artifact+pytest] :: ~45-65k | ETA 3-7m (cap 10m)
S2: in[contract+diff+checks] -> hydrogen [critic|gemini-4-hydrogen] -> out[findings<=150w] :: ~15-25k | ETA 1-2m (cap 3m) [conditional]
```

| Preset | Shape | When to pick |
|---|---|---|
| `code-artifact` | `coder` (`artifact`) + conditional cross-vendor `critic` | Multi-file bugfix or feature with deterministic pytest/check oracle |
| `research-3lane` | Cheap `gatherer` / script filter → strong synthesizer | Heavy search, log mining, or doc/paper reading (keeps orchestrator blind to raw bulk) |
| `triage-batch` | Disk extraction → parallel cheap `answer` workers → digest table | >3 inbox/mail/link items |
| `plan-review` | Draft plan → fresh cross-vendor `critic` (*Elephant–Goldfish*, `[C]`) | High-stakes or costly multi-step plans before coding |
| `hierarchical-read` | Read-only sub-orchestrator (`depth<=2`, `max_children<=3`) | Wide read-only survey (>20 files/papers); **never** for writes |
| `custom` | Explicit `S1..Sn` rows with `in -> worker -> out :: ~budget \| ETA (cap)` | Novel flows that do not fit a preset |

- **ENFORCED `plan-gate` & Session orchestration table:** `plan-gate.py` blocks ANY subagent or `delegate/ask` call without an active `ask plan` (or explicit user waiver via `ask plan --waive "<reason>"` — always ask Lucas first). Generate the compact `<=8`ch table (model legend + numbered task list + Role/Model columns) via `core/run tools/delegate/ask plan <spec.json>`, then execute via `ask run <plan_id> [step]` (or `ask --only`).
- **3-level split:** (1) Deterministic scripts (`0 tok`) for counting/filtering/aggregation (*code-before-model*); (2) Small/free models (`nemotron`, `claude-low`, `deepseek`, `luna`) for narrow quote-anchored `gatherer`/`summarizer`/`triage`/`ideator` tasks; (3) Paid `medium` models (`sol`, `hydrogen`, `sonnet-agy`, `claude-medium`) for coupled `coder` edits and deep `critic` reviews.
- Classify every step as **Deterministic**, **Probabilistic**, or **Human gate**, and enforce `ETA (cap)` per step (cancel & escalate on idle/cap).

### 3. Implement (keep the orchestrator blind to raw bulk)
- **Zero raw bulk in orchestrator:** never paste full source files, huge diffs, or raw logs into the main thread.
  - *Discovery / triage (three-lane):* run a cheap `gatherer` worker or a short Python filter script; orchestrator reads only the `<=400`-word digest (`<=1.5k` tok) with `file:line` pointers.
  - *Code / file edits:* dispatch via `core/run tools/delegate/ask <contract>` (`return: artifact`) or an isolated subagent with a file brief.
- **Narrow contracts (subagent `<100k` guard):**
  - `<=3–5` `write_paths`, surgical `read_paths` (inlined up to `3k` tok), 1 cohesive responsibility, and pre-written checks in `checks:`.
  - State `budget_tokens: 75000` (default) so the worker returns `status: split` early instead of burning 200k exploring.
- **Parallelism & concurrency:**
  - **Serial by default.** Hard cap **1 active worker per quota pool** (`agy-gemini-pro`, `agy-gemini-flash`, `agy-3p`, `codex`, `claude-code`, `free`), enforced by `core/state/active_workers/` (`BUSY` = exit 75).
  - At most **2 paid pools in parallel**, only for strictly disjoint `write_paths` (no shared interface boundary) or breadth read-only work; after a parallel write wave, run an integrated check on the combined tree.
  - Prefer under-used paid pools (`sonnet-agy` on `agy-3p`, `sol` on `codex`) before `claude-code`; `deepseek` is the fallback.
  - **Native AGY subagents:** read gatherers use `Model="flash_lite"` (never `flash`, which routes to `hydrogen`); **max 1 native subagent at a time**.
  - Always launch async workers as **harness background tasks** (or `invoke_subagent`), **never** shell `&` (silent deaths stall sessions).
- **Routing & cost guards:**
  - **Provider diversification:** prefer a worker from a different provider/quota than the orchestrating harness when capability and cost tie (free routes first).
  - **EXTREME COST models (`gpt-6.2-astra`, `fable` / Opus-max):** never auto-route; require explicit user OK and high-stakes justification.
  - **Data confidentiality:** never send secrets, personal data (LGPD), or confidential proposals/peer reviews to external/free workers (`core/tools/secret_law.py` + CNPq compliance).

### 4. Verify (hard anchors, never self-certification)
- **Deterministic oracle first:** the wrapper or orchestrator executes `checks` — a worker never edits its own tests/checks and self-report never counts as done.
- **No self-rated confidence:** require `Assumptions`, `Unverified`, and `Left untouched`. Any non-empty entry triggers a **fresh cross-vendor `critic`** (`--skip-vendor <author_vendor>`) seeing `contract + diff + check output` (also spot-check 1-in-N clean runs against spec gaming).
- **Rejection & rollback:** if `critic` rejects an applied artifact, revert its `write_paths` cleanly (`git restore -- <paths>`) before retrying or escalating.
- **Bounded retries:** retry `<=2` only with **new** external signal (`## Last Failure`: stderr, failing test, critic findings), then escalate cheap → strong → orchestrator. Never rescue a failed worker by reading its files into the main thread.
- **Mandatory failure scoring:** record failures and hallucinations via `core/run tools/delegate/ask --rate <row> -1 "[HALLUCINATED-PATH] ..."` (auto-scored on failed runs; `[HALLUCINATED-PATH]` carries heavier penalty in `score.py`).
- **Session close (`/roundup`):** `roundup` runs `ask plan --diff --apply-calibration` at zero token cost to calibrate ETAs/tokens/routing from Planned vs Actual; propose `roles.txt`/`/orchestrate`/`orchestration-ranking.md` updates only on `[DEMOTE]`/`[ROLE-GAP]`/recurring drift.
- **Return cap:** every worker/subagent reply entering the orchestrator stays `<=400` words / `<=1.5k` tokens (`head + tail` + pointer to full file on disk).

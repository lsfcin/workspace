# Delegate — Specs
> How a worker runs on another harness, and the traps each call has.

**A worker can run on another harness, from any harness, through bash: prompt in, one file out, read-only.** An outside panel is one call, `core/run tools/delegate/ask --out <file> <prompt>`, which walks the chain declared in [`core/workers.txt`](../../workers.txt) and skips a model that gave no verdict; `--list` shows every worker with its live check and call stats. Each worker's id is its row's `id` there; what its model can do is [`core/models.txt`](../../models.txt). A worker's *WHO* pre-prompt is a role in [`core/roles/`](../../roles/CONTEXT.md), the single source for delegate and domain roles; this file holds only the harness traps. The spawner writes files from the output, never the worker. One row below per harness in `core/workers.txt`, held by a test.

| Harness | Call (verified 2026-10-19 unless dated) | Traps |
|---|---|---|
| Codex (GPT) | `codex exec -s read-only -m <id> -C <workspace> --ephemeral -o <out> "<prompt>" < /dev/null` | the binary ships inside the ChatGPT desktop app's `resources/`, off PATH; without `< /dev/null` it waits on stdin; `-s read-only` reads the tree and writes nothing; refuses to generate or rank political persuasion aimed at a voter group (6 of 9 generators and the judge, 2026-10-19), and offers source, clarity and feasibility checks instead; `-c tools.web_search=true` makes it a working fact-checker with primary URLs |
| Codex with Google auth | same call with `-s workspace-write -c sandbox_workspace_write.network_access=true --add-dir ~/.config/workspace-<service>` in place of `-s read-only` (verified 2026-10-26) | `read-only` cuts the network and the token refresh's write; a token expired outside the sandbox still needs `auth <alias> --reauth` from the spawner |
| agy (Gemini) | `agy --disable-slash-commands --model <id> -p "<prompt with the files inlined>"` | model before prompt; headless needs no tools; `--dangerously-skip-permissions` is refused by Claude Code's auto-mode classifier; `agy models` lists ids and says whether it is logged in |
| OpenCode (DeepSeek, GLM) | `env OPENCODE_CONFIG_PROJECT_DISABLE=1 opencode run --standalone --format json --agent wos-read\|wos-write -m <id> "<prompt>" < /dev/null`, cwd = the tree the worker must see (verified 2026-12-28, v2.6.7) | the answer is the `text` events of the JSON stream; v2.6.7 (2026-12-26) removed `--pure` and `--dir` and stopped reading `OPENCODE_PERMISSION`, leaving the free workers dark until 2026-12-28; edit denial now lives in the global agents `~/.config/opencode/agents/wos-{read,write}.md` (`--agent`; hidden agents are not selectable); `--standalone` avoids the shared service bus; a project's `AGENTS.md` is instruction-loaded unless `OPENCODE_CONFIG_PROJECT_DISABLE=1`; free openrouter routes rate-limit upstream (10 `retry` events then one `error` event, exit 0 — classify reads the error text); `wos-read` denies `edit` + `external_directory`, `wos-write` denies `external_directory` only |
| Ollama (local) | `ollama run <id> "<prompt>"` (2026-11-20) | text only, no tools; a 9B model describes and does not judge |
| Claude Code | `claude -p "<prompt>"` | the host harness: `core/tools/workers.py` has no adapter for it; spends the quota the other calls exist to save |

## Supervision and cost guards

- **Background tasks only:** run async workers via the harness's native background-task / subagent mechanism, **never** via raw shell `&` (a silent worker death leaves the orchestrator stalled).
- **EXTREME COST routes (`gpt-6.2-astra`, `fable` / Opus-max):** marked `EXTREME COST` in `core/workers.txt`; excluded from automatic `produce.py:ladder()` routing and allowed only via explicit `--only` with Lucas's OK.
- **Orchestration & evidence ranking:** see [`core/skills/orchestrate.md`](../../skills/orchestrate.md) and [`orchestration-ranking.md`](orchestration-ranking.md).

## Minimal contract example

Validate any contract before dispatching (`0` tokens): `core/run tools/delegate/ask --validate <contract.md>` (or generate one with `core/run tools/delegate/ask run --task "<goal>" --role coder --write <path> --check "<cmd>" --emit`).

```markdown
---
goal: Short, testable goal
work: draft
role: coder
return: artifact
budget_tokens: 75000
read_paths:
  - path/to/file.py
write_paths:
  - path/to/file.py
checks:
  - pytest -q path/to/test_file.py
---
## Context
Describe the change, constraints, and acceptance oracle concisely.
```

## Contract and verification rules

Current policy. Constraints are pass or fail: no vendor in an interface; what leaves passes `core/tools/secret_law.py`; a worker never touches its checks nor writes outside `write_paths`; each run has a ceiling (tries, deadline, tokens); `core/tools/worker_guard.py` admits each spawn. Priority: reliability → quality → cost → simplicity → coverage → speed. The orchestrator is a role, not a vendor.

- **Contract** (`delegation.py`): YAML frontmatter `goal, work, role, read_paths, write_paths, checks, attempt, return` (no `key: value` lines in commands), then `## Context` and, from attempt 2, a bounded `## Last Failure`. Stable prefix first (role, return format), task last, for prefix-cache hits. `read_paths` inline up to ~3k tokens; larger go by path to a worker that reads files, else `blocked`. Deadline comes from the worker's log, not the contract.
- **Status** `ok | blocked | split | fail`: `blocked` names what it searched and asks ≤3 questions; `split` returns subtasks, depth 1. No self-rated confidence: the worker lists assumptions, unverified claims and what it left untouched; a non-empty list goes to review.
- **Return modes:** `answer` (≤1.5k tokens, fixed fields first, middle cut with a pointer to the full file); `artifact` (path, hash, check results; the orchestrator does not read the file); `patch` (one diff from an isolated `git archive` copy, no worktree).
- **Verification**, cheapest first, run by the wrapper: checks written before delegating; a per-`work` checklist; a reviewer on contract + diff + check output. Prefer a different vendor whenever ≥2 healthy vendors exist. On a single-vendor install, release the author's pool slot, then log and launch a fresh independent critic session with that vendor, keeping the shared deadline, quota and `secret_law` checks. If `critic: always` cannot run or produce a verdict, hold the artifact and report the reason. The reviewer is skipped only with a strong oracle and a good logged rate, and 1 in N skipped runs is still reviewed. The orchestrator reads only findings.
- **Retry only with new signal** (stderr, rejected diff), then escalate cheap → strong → orchestrator.
- **Pools:** six quota pools (`agy-gemini-pro`, `agy-gemini-flash`, `agy-3p`, `codex`, `claude-code`, `free`); serial by default; at most two active workers per pool (in parallel only for disjoint modules or breadth research). Native AGY read gatherers use `flash_lite`, never `flash`. Neon orchestrators stay ≤35–40 turns and ≤95k.
- **Calibration cutoff (2026-12-22 UTC):** `--reroute` previously logged failures for steps that never ran. Failure rates that include samples dated through the cutoff may be inflated. Keep the original `plan_runs.tsv` history.

## Target Architecture — Transparent Orchestration

**Target, not yet built** — waves in [`core/ROADMAP-orchestration.md`](../../ROADMAP-orchestration.md). Deterministic tools do the heavy work at 0 tokens; hooks act as a secretary that delivers state, runs prerequisites and records telemetry; skills keep only judgment.

### Hooks: four archetypes, one dispatcher

`core/hooks/dispatch.py` is the single internal contract, `{decision, updated_input?, model_context?, user_notice?, background_job?}`; each harness shim maps it to a channel the model actually reads. Synchronous hooks have a **<500 ms** budget and an explicit per-shim timeout; heavy work runs in the background. The dedicated PDF translator is the sole exception, with a **120 s** hook timeout.

| Archetype | Hooks and triggers | Job |
|---|---|---|
| 1. Pre-enrichers | `global-bootstrap-inject` (`SessionStart`); `repo-bootstrap-inject` (`wos/take` or first resolved repo touch); `scope-and-context-inject` (pre read/write); `budget-pulse` (prompt submit) | Bootstrap blocks ≤250 tok. Scope adds folder context once and active-worker hints, and suggests a trim once per file at the `limits.env` threshold (≥80% of projected `size-gate` lines or chars). Pulse reports `peak_ctx` and cache hit |
| 2. Self-healers | `read-translator` (pre read); `shell-translator` (pre shell); dedicated PDF translator; `smart-plan-bridge` (pre delegate/subagent) | LOD and one `rtk` rewrite, PDF twins, and plan bridging. Reads and `ask run --task` always pass; only unplanned multi-step writes and `EXTREME COST` block |
| 3. Four safety-gate categories | branch/lock; secrets/LGPD; extreme-cost; hard-limits/schema | Fold legacy gates into these four categories: branch ownership with real redirect parsing, `secret_law` on every send (critic/failover/`copy_ignored`), verifiable human approval (never an agent-typed flag), and size, first-line and issues caps |
| 4. Passive observers (async/post) | `telemetry-observer`; `quota-and-catalog-observer` (session start, on 429); `compaction-observer` | Canonical telemetry and `web-retry` hint; quota TTL 15 min, catalog TTL 24 h (daily refresh), new models staged as `candidate`; wipe seen-markers on compaction (or >40% drop in last-turn input) |

**Prefix stability.** Keep the static system prompt fixed. `global-bootstrap-inject` delivers global state once at `SessionStart`: bands from `40k` (`limits.env`), live quotas, `WOS_PARENT_WORKER`/`WOS_PARENT_VENDOR` and `candidate` model alerts (never a repo roadmap before knowing the repo). At `wos/take` or the first resolved repo touch (read/write/shell targets resolved to the real Git root, including OpenCode events missing `cwd`), `repo-bootstrap-inject` delivers that repo's `ROADMAP*.md`/`ISSUES*.md` and outbox summary, deduplicated per `(session, repo_root)` on model delivery.

**Budget pulse.** Read thresholds from `limits.env`. Send the advisory `40k` pulse once per session before the `60k/80k/100k/120k/140k` band notices; preserve its marker across compaction and rearm only below `40k`.

**PDF auto-twin.** Convert the text layer inline via `pymupdf --describer none` on CPU for PDFs ≤50 MB in a dedicated 120 s hook. Disable OCR and source-URL fetch in inline mode, use authorized scratch in plan mode, enforce a 90 s internal deadline with child-tree kill, deduplicate by source hash/mtime, keep existing `img/` until atomic publish succeeds, deliver by rewrite or `core/run`, and on failure show a visible hint and remember the failed source version so retries do not re-trigger conversion. Queue heavier/OCR work in the background.

### Cross-harness fallback and canary

| Missing capability | Fallback |
|---|---|
| Session start | Deliver the global block once via `wos/take` stdout or the first model-visible invocation (AGY: `PreInvocation`) |
| Missing `cwd` or unresolved repo | Resolve from tool targets and known session paths; defer the repo block until `wos/take` or a tool target identifies the real Git root; keep the same `(session, repo_root)` dedup key |
| Argument rewrite | `core/run` wrapper translates before the tool |
| Pre-tool message to the model (OpenCode, Copilot) | move to post-tool output or `core/run` stdout; never a user-only channel |
| Post-tool message | one-turn spool in session state |
| Compaction event (AGY, Copilot) | last-turn input drop detector |
| Session close | only `wos/roundup`, never Claude `Stop` (fires every reply) |
| Worker peak | mark `unmeasured`, never drop the column |

**Canary rule:** a harness capability counts as supported only after a test shows the model received the message or rewrite, within its latency budget and timeout. Emitting JSON is not proof.

### Anti-drift invariants

- Per-harness canaries prove model-observed message or rewrite delivery within `<500 ms` for dispatch and the `120 s` PDF timeout.
- Lint forbids literal model IDs outside `core/workers.txt`, `core/models.txt` and tests, and any safety-gate category beyond the four above.
- Unit tests enforce cross-vendor critic routing with ≥2 healthy vendors and logged fresh same-vendor fallback with one vendor.
- Config tests assert `take`, `budget-pulse` and `scope-and-context-inject` read `limits.env` (`40k/60k/140k`, `80%`) and `peak_ctx == max(turn_input)`.

### Deterministic tools

| Tool | Contract |
|---|---|
| Router (merges `plan_route.py`, `produce.py:ladder`, `read_route.py`) | Success rate `(ok+2)/(total+3)`; quarantine below 30% (≥3 calls/7d) or 3 straight failures; timeouts cool the pool; prefer a different-vendor critic when ≥2 healthy vendors exist, else release the author's pool slot and log a fresh independent same-vendor session under the shared deadline, quota and `secret_law` (hold with a reason if a required critic is unavailable); `waived`/`reroute` are not failures |
| `quota.py` | `pools.tsv` + `flock`, no database; `used_pct, observed_at, resets_at, cooldown_until, source`; expires after `resets_at`; stale means refresh, neither free nor full |
| `catalog.py` (new) | Daily refresh (24 h) from official CLIs, apart from curated policy in `core/workers.txt`; no hardcoded model names; no promotion without trial |
| Plan engine & admission | Atomic step reservation (`running`, pid, `base_head`), lock released while the worker runs, atomic publish; **RAM-aware admission** checks `MemAvailable` before admitting a 2nd parallel heavy CLI worker and launches workers inside an isolated slice (`wos-workers.slice`, `MemoryHigh` throttle before kill + orphan daemon reap); failover over ≤2 other pools, no revisit, one shared deadline and budget, `secret_law` rechecked; critic as a visible row; `--reopen`, `--approve`; strict `--reroute` |
| Sandbox and parser | Preflight size cap, >25 MB directories and check paths; `check_cwd: repo\|workspace`; `copy_ignored` filtered by `secret_law`; outside writes never penalize the worker |
| Telemetry | One `<workspace-root>/core/state/` for every repo; `session_id` kept to close; all plans of the session calibrated |

### Skills

`/orchestrate`: when to delegate, how to slice (one responsibility, ≤5 `write_paths`, checkable), escalation. `/roundup`: the human closing ritual; collection and scoring are one call. `/take`, `/handoff`: branch name and goal. Bands, reroute commands and format checks live in hooks and tools.

### Two measures, never mixed

| Measure | Definition | Used for |
|---|---|---|
| `peak_ctx` | largest single-turn context, normalized per provider (Anthropic: input + cache read + cache create; Codex input already includes cached) | context grade (60k = 10 → 140k = 0; half orchestrator, half mean of workers); never a sum of turns |
| `billable_tok`, `cache_hit%` | sum over turns of uncached input + weighted cache read and output | quota, cost, model choice |

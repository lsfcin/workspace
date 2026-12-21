# Orchestration Roadmap

> Delegation, routing, hooks, model catalog and telemetry. Target architecture and contract rules: [delegate/SPECS.md](tools/delegate/SPECS.md). List policy: [/ROADMAP.md](../ROADMAP.md).

## Intent

**🔴 One delegation policy, provider-agnostic, in four runnable versions** (Lucas, 2026-11-26)
*What* — one rule for outside CLIs (`core/tools/workers.py`, `core/workers.txt`, `core/models.txt`) and each harness's own subagents. Delegation is one shell command, `delegate <contract>`, from any harness; `delegate/ask` becomes its `answer` mode. In multi-vendor installs every role has account redundancy (`core/workers.txt` holds ≥2 accounts per `job`, `--check` catches loss of redundancy) and reviews prefer another vendor; single-vendor WOS installs gracefully fall back to a fresh independent critic session after releasing the author's pool slot. Delegation is the primitive; `core/flows/` composes it, and `code/flows` is weighed as runtime only in v3. The gain is a small orchestrator context, not cheaper spawns (`core/experiments/delegation.md`, `output-cost.md`). Evidence: `outputs/orquestracao-panel{,2}.md`, `outputs/orquestracao-pesquisa.md`, https://claude.ai/artifact/De1y5RP5c7bmDNjddHVjj7.
*Why* — work had narrowed to outside workers and lost the intent; trusting a faulty worker is the biggest source of rework.
*Done when* — one rule over one log answers "who does this task", whichever harness orchestrates.

Waves are in dependency order: O0 → O4.

## O0 — Telemetry, identity, canonical state

**🟡 [quota-pacing-and-live-catalog] Live 5h + weekly quota pacing and session-burn learning** (Lucas, 2026-12-15)
*What* — AGY readers and routing exist (`quota.py`). Left: Codex (`~/.codex/sessions/**/*.jsonl` `rate_limits`) and Claude (`statusLine`) readers; expiry after `resets_at`; `quota_log.tsv` from `take`/`roundup`/worker deltas. Refresh the catalog daily (24 h, CLIs vs `core/workers.txt`) and `core/benchmarks.txt` after 14d or on a new model, keeping Lucas's overrides.
*Why* — seed or expired snapshots misroute. *Done when* — every pool reads a real source and none survives its reset.

**🟡 [orchestration-telemetry] One identity and one state across repos**
*What* — canonical `WOS_STATE_ROOT`; propagate `WOS_PARENT_WORKER`/`WOS_PARENT_VENDOR`; per-provider `peak_ctx` vs `billable_tok`/`cache_hit%` (`agy --output-format json`, `PLANNER_RESPONSE`, Codex `last_token_usage`); keep `session_id` through `roundup`; align `take` with `limits.env`, starting at the `40k` advisory.
*Why* — nested-repo sessions do not feed calibration and Codex/AGY peaks are blank. *Done when* — a subrepo session with each of those workers records peak and calibrates the root router.

## O1 — Router, safe parallelism, plan and sandbox

**🟡 [deterministic-control-plane] Deterministic facade, pool-aware routing, FSM wizards** (Lucas, 2026-12-10/14)
*What* — stateless modules under `core/run` (`<200L` each, ≤10 scripts / ≤1,500 LOC, 30-day usage pruning via `.wos/usage.tsv`, no daemons). Left:
- **Router:** merge the three routers (Bayesian rate, 0%-ok quarantine, timeout cooldown, parent vendor). Unit-test cross-vendor critic routing and the logged single-vendor fallback; canary single-vendor slot release, independent critic and held artifact when required review is unavailable.
- **Plan & RAM admission:** atomic step reservation and recoverable publish; check `MemAvailable` before admitting a 2nd parallel heavy CLI worker, run workers inside an isolated `wos-workers.slice` (`MemoryHigh` throttle before kill + orphan Codex/Playwright daemon reap), and audit host `systemd-oomd`/zram/swap thresholds so healthy agents are not killed prematurely; finite failover under a shared budget; visible critic; `--reopen`, `--approve`, strict `--reroute`; `~Peak`/`~Bill` columns.
- **Sandbox:** preamble-tolerant parser, `check_cwd`, filtered `copy_ignored`, preflight of size cap and >25 MB directories; `heredoc-gate` `->` false positive.
- **Fase D:** (1) E2E on Codex, Antigravity, Claude Code, with subagents and cross-delegation; (2) D5 `session-demands-list`: `--demand` at `take`/`ask plan`, enforced at `roundup`, with the orchestration table at start and `ask plan --diff --apply-calibration` at end; (3) D6 `orchestrator-read-gate` for wide reads (`>80L`, code, ROADMAP, ISSUES) without waiver; (4) D7 orchestrator context diet, keeping `CONTEXT.md` injection: stdout cap on ad-hoc dumps, short `take` summary, `ask contract --new`, `lock-gate` (`>` in `python3 -c`) and `secret_law.py` (`orchestrate.md`) false positives; (5) S3b (`reminders.py` diet, LUT redirect audit, 0-token smoke `<5s`), S2b (`ship`/`roundup` FSM, trace miner), S4-org (`core/features.txt`, in-process `dispatch.py`). Plan name-collision check: `outputs/delegate/20261215-171351-claude-medium.md`. Replicate to `craft`, `SETUP.md`, `[session-carry]` only after `delegate/` proves gains.
- **Adaptive context** (Lucas, 2026-12-15): the agent may continue, compact, finish the step or hand off (other vendor allowed) at semantic boundaries; mandatory autocompact stays the safety. (i) read thresholds from `limits.env`, starting at `40k`, and tune by tool/model/role; (ii) advisory templates, not commands: advisory, decision point, limit approaching; (iii) checkpoint before renewal keeps requirements, constraints, decisions, progress, evidence, discards, next steps; (iv) keep the transcript and re-read slices by pointer; (v) no repeated notices, back-to-back compactions or recursive delegation; (vi) inspect what each CLI offers (autocompact, subagent and per-role limits, requested compaction, history recovery, agents across renewal), else a shared adapter; (vii) measure context, compactions, tokens, cache, quota, rework, success; compare compaction vs handoff. Refs: AutoCompact 2610.02163, HarnessTax 2612.05657, Compaction-Friendly 2610.31778, MemGPT 2310.08560.

*Why* — 27 AGY sessions (2026-12-14): 79% of 495 calls were lookups or ceremony and turns 41+ burned 60% of cache reads; parallel multi-agent costs ~3.75× single.
*Done when* — Fases A–D pass their `fires.tsv` checks in ≥2 real sessions: `ask plan`/`run` drives artifact and critic cycles in multi-vendor and single-vendor installs, LUTs and `wos state` active, `/orchestrate` routes under ≤40 turns / ≤95k.

**🟡 [delegate-v1] v1 — produce and route** (built, A/B 3/3 blind wins)
*What* — left: `patch` mode; `work`→route table `.txt`; `resume` column; cache canary; `job` in `--list`; coder canary; kimi/dsh; daily catalog refresh (24 h, AA v5.0.2); CNPq AI confidentiality rules; `/craft` adopts the contract (`outputs/craft-audit.md`).
*Why* — produce/route works, recovery and craft use are unproven. *Done when* — a failed check recovers, and one craft code-until-green step on a cheap worker matches Claude at equal quality.

**🟡 [orchestrate-by-default] Every plan is built from delegations** (Lucas, 2026-11-26)
*What* — live and A/B-proven. Left: orchestrator × worker matrix (`{claude, agy, codex}` × `{free, codex, agy}`).
*Why* — −98.6% orchestrator context at higher blind quality (`25/27` vs `19/27`). *Done when* — the reminder fires at take and plan in two harnesses and the matrix is in `core/experiments/delegation.md`.

## O2 — Live catalog

**🟡 [live-model-catalog] New models reach the router without hardcoding**
*What* — on `workers.txt`: add `gemini-helium` (low..xhigh; Lucas: good and cheap; benchmark after the Gemini weekly reset, 2% left on 2026-12-19; outbox `a6c01113`), `gemini-4-carbon`, `gpt-6.3-astra` and a `copilot` adapter; remove hardcoded names (`critic.py`, `plan_route.py`, `session_cost.py`); daily async drift check marking `candidate`, no auto-promotion, no SQLite.
*Why* — new models are invisible to routing. *Done when* — a new CLI model shows as a candidate within a day.

## O3 — Invisible secretary hooks and canary parity

**🟡 [secretary-hooks] Hooks deliver instead of punish, proven per harness**
*What* — one contract in `dispatch.py`, `<500 ms` for normal hooks and a timeout in every shim; fix mute delivery channels (ISSUES § Harness delivery); `smart-plan-bridge` over `ask run --task`; anti-drift lint/config tests from `SPECS.md`:
- **Bootstrap** — `global-bootstrap-inject` once at `SessionStart` (global state only); `repo-bootstrap-inject` at `wos/take` or first resolved real Git-root touch (including OpenCode missing `cwd`), deduplicated per `(session, repo_root)` on model delivery.
- **Advisories** — `budget-pulse` reads `limits.env` for a once-per-session `40k` pulse (preserved across compaction, rearmed only `<40k`) before `60k..140k`; `scope-and-context-inject` suggests one trim per file at `≥80%` of projected `size-gate` lines or chars.
- **PDF** — dedicated `120 s` translator for pure-CPU text-layer twins `≤50 MB` (`pymupdf --describer none`), `90 s` internal deadline with child-tree kill, OCR/source-URL disabled inline, authorized plan-mode scratch, hash/mtime dedup, atomic publish preserving `img/` on failure, delivery via rewrite or `core/run`, and non-retrying failure hint; queue heavier/OCR work in the background.
*Why* — the same hook works in one harness and vanishes in another, costing retries. *Done when* — per-harness canaries prove dense PDFs, timeout/child cleanup, model-observed delivery and deduplication.

## O4 — Diet, validation, evolution

**🔴 [wos-diet] Cut the workspace OS itself** (Lucas, 2026-11-26)
*What* — delegated cuts of `.md`/hook load (`context-window.md` Results 4–6), `/orchestrate` to the bone, planned-vs-real panel and 50/50 grade in `/roundup`. Next, after `[deterministic-control-plane]`: `[session-carry]` → `[delegate-v1]` → `layagrep`/`kev` RLCD PoC, `[context-inject-ablation]`, and evaluate `headroom`, `TokenEconomizer`, `CONTEXT.md` `API` column (~4.9k tok), silent advisors in `core/features.txt`, `docs-ufrpe` per-session reads.
*Why* — sessions reach 100k fast; the orchestrator judges a cut natively, and each cut shrinks every later context.
*Done when* — session-start and gate-read tokens are measured before and after, an A/B shows the drop, and each route's rate on these contracts is logged.

**🟡 [subscription-review] Keep or drop ChatGPT as a route** — decide by 2026-12-26
*What* — 2026-11-26: codex 29 calls, 100% ok, median 52 s, out of the chain since 2026-11-20; blind sample (`outputs/chatgpt-blind/`, n=5) tied; sol/terra/luna not called then.
*Why* — monthly renewal; cancelling means the free plan. *Done when* — Lucas decides from the numbers.

**🟡 v2 — measure, and make a flow when none fits**
*What* — after `ask --score`/`--rate`: reviewer gate by logged rate; a repeated failure becomes one role pre-prompt line, kept only if it passes logged cases. Draft a flow from `core/flows/_template.md` when none fits, adopted with Lucas's OK. First cases: deepseek doc-desc timeout, codex doc-desc bad-format, agy fig-vision stall on two PDFs.
*Why* — rates and flows are unmeasured. *Done when* — `--list` prints rates for both layers and one drafted flow ran end to end.

**🟢 v3 — learn**
*What* — learned router/cascade only with hundreds of labelled runs per `work`; three-arm routing test (`core/experiments/routing.md`); JEV/Laya/Kev decision models (`brain/goals/workspace-os.md` `[jev-laya-wos]`); per-role prompt optimisation; workflow memory; `code/flows` runtime; Gemini image worker (never local FLUX: RAM); debate/research/summarizer flows, local first (ollama, `code/dobra`, [textfold](https://github.com/chenxiachan/textfold)); shared agent board; specialist SLMs only on a measured misroute (`core/refs/airbnb-slm-finetuning-production.yaml`, `core/refs/terminal-rsi.yaml`); zcode once its CLI has a model (ISSUES `b20261120-zcode-headless-no-model`); ACP, LiteLLM. Leads (`refs/REFS.md`): respan-gateway, infinity-runtime, harness2, code-mode, omega-loop/advisor, egm, taiga-s1; runner patterns (DeepSeek Harness/Cordis/bubblewrap, Kilo, Cline, jcode); explicit roles vs none on three tasks (Lucas, 27 Sep).
*Why* — learning before data is guessing. *Done when* — Lucas picks a router from measured options.

## Soaking

> Shipped items proving themselves in `core/state/fires.tsv`; they leave after ≥2 real fires in distinct sessions (`core/tools/wos/close/soaking.py`).

- [wos-lut] — `.wos/{sym,doc,map}.tsv` generator + git-hook refresh (`core/tools/wos/session/lut.py`)
- [wos-state] — boot snapshot `<=25L` (`core/tools/wos/session/state`)
- [soaking-fires] — `SOAKING` + `fires.tsv` audit in `roundup` (`core/tools/wos/close/soaking.py`)
- [session-reap] — orphan PGID/lock/agent-cache cleanup (`core/tools/wos/session/reap`, `session-prune.py`, `disk/ubuntu downloads`)

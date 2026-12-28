# Workspace issues — delegation
> The `### Delegation (O1)` section of [`ISSUES.md`](ISSUES.md), split off 2026-12-28 with Lucas's OK — the list was at 99% of the size cap. New delegation, panel, plan and sandbox-copy defects go here.

Delete resolved issues only with matching passing regression proof. Tools own measurements (core/SCHEMA.md). (MM-DD) = agent-observed, 2026; `audit` = 12-21 orchestration audit. Waves: core/ROADMAP-orchestration.md.

## Delegation (O1)

- `locked_plan` locks the plan during the run, serializing parallel `ask run` (audit; Fatia 2b: `outputs/fatia2-control-plane-plano-20261221.md`).
- `ask plan` (12-21): `--reroute` fails silently if stdout is discarded, blocks approved `extreme cost` routes without `--approve` (even on `--record`; Branch 2a-2); an ok/fail step cannot rerun (no `--reopen`), so critic retries bypass the plan; past-session human gate unrecorded.
- Sandbox (12-19/21): root is the nested repo; workspace-relative checks (`code/isoroll`, `.venv`) fail, `ask --validate` silent; `! grep` on a missing file passes; planner writes a directory as `write_paths` refused for >25 MB ignored files; contract preflight omits projected lines+chars checked by `size-gate.py:29`; `critic (hydrogen)` falsely flags `.agents/skills/*` as modified in copy; `sandbox.make()` drops `+x` on `core/hooks/git/pre-commit`, breaking `test_lock.py` inside sandbox copies; `neon` hits 900 s timeouts as automatic `coder` (3/4 calls) and on Claude Code math/contest runs. Consider a per-contract timeout or cooldown and keep the global default.
- Deterministic steps show a 1m cap whatever the gate takes (isoroll ~480 s; 12-19).
- Orchestrator writing during a worker run is not warned; only it fails (12-19).
- Hidden automatic `critic` (`sol`, unmeasured) without `critic: never`, absent from plan table; with one vendor and `critic: always`, `produce.py:105` can fail review and `plan_ops.py:178` can publish unreviewed; `~Tok` is cumulative, not peak (12-21; Fatia 2b prerequisite before parallelism).
- `delegate/ask` (`sandbox.py:108`): parallel `sandbox.make()` on dirty root fails 39/40 with exit 128 on `index.lock` (fix in Fatia 2b: temp `GIT_INDEX_FILE`; historical 12-16 wrapper 128 fixed in `5b8600a9`). `ask run` should warn that editing the repo while workers run breaks the run (Claude Code).
- `ask plan` (12-22): a step's `route` in the spec is ignored without a word (all went to `sol`); a worker's copy lacks git-ignored imports not named in `read_paths` and has no GPU or Playwright, so 4 of 6 coder steps ended `fail` with usable code (salvaged from `kept:`); a timeout (`hydrogen`, 2 tries, 25 min) keeps no copy. Check imports of `read_paths` before the run and keep the copy on timeout.
- `delegate/ask --list` shows `live ok` for a mute deepseek worker (100 s). `b20261124-deepseek-hangs`
- `delegate/ask` takes only a file path; text gives a traceback. `b20261109-panel-ask-text`
- `delegate/ask` drops in silence contract text outside the headings it knows (`## Context` etc.); refuse instead, naming the heading. `b20261225-contract-text-dropped`
- A quota miss rests both worker and provider for a fixed 6 h (`core/state/pools.tsv`); a good answer clears only the worker, so a provider that is back stays closed. `b20261226-double-cooldown`
- `delegate/ask` refuses every agy delivery: agy's own hooks write `core/state/*` inside the sandbox copy during the run (counted as writes outside `write_paths`), and the retry then trips the confidential-payload guard. Ignore `core/state` hook files in the sandbox diff. `b20261224-agy-hooks-sandbox`
- `roundup` crashes (FileNotFoundError in `lock.git`) when the session still holds a worktree that was removed: `held_by()` should drop locks whose folder is gone; `_summarize_prune` also printed bytes as a count. Naming the repo works around it. `b20261224-roundup-removed-worktree`
- `delegate/ask`: when a first try fails, the retry is refused as confidential (CNPq/LGPD) because the failure log enters the prompt (harness files, test text); seen 3× on 2026-12-26 (D1a neon, A1 hydrogen). Also a check path outside the copy fails with exit 1 and reads as the worker's fault. `b20261226-retry-secret-gate`
- Edit/Write tool calls on a free governed repo leave dirt no session owns (`dirt.py` attributes shell writes only), so `wos/take` then refuses and recovery needs Lucas to commit or stash — hit 2026-12-27 in code/freeai. The rule stands (take before the first write); the stranded state has no self-service undo. `b20261227-dirt-no-owner`
- `delegate/ask` cannot attach images; PNG paths went as prose. `b20261117-panel-images`
- Panel answers reach Lucas without domain check (UFAPE PDF cited as UFRPE, 11-13). `b20261113-panel-domain-check`
- Panel blocked on CPF: `secret_law.redact` first. `b20261116-panel-pii`
- Panel workers lack web: Codex and argon failed a public URL (11-23).
- `artifact` copy lacks `brain/` and skill mirrors; `verify.py fast` fails there (11-26).
- `core/state/pools.tsv` keeps `claude-code` at `0%` (`source: seed`, 2026-12-15) without a live sampler, skewing `ask plan` routing.
- `delegation.py:137` silently drops contract `##` headings other than `## Context` and `## Last Failure`; inside `produce.py` sandbox copies, Claude/AGY hooks write `.zcode/`, `core/state/fires.tsv`, `claude_ctx_seen_*` and entropy checks touch `.wos/{doc,map,sym}.tsv` + `core/scoreboard.tsv`, triggering false `outside write_paths` failures [src: agent 2026-12-22].

# Read amplification
> Do our own gates make a session read the same file more than once — and what does that cost?

Asked by Lucas (2026-08-15): *"does a session, due to our hooks/gates, re-read the same context file more than once?"* It is the sharpest question anyone has put to the enforcement layer, because it points at a cost this workspace **imposes** rather than one it inherits. `context-gate.py` demands a whole `CONTEXT.md` chain before any file access in a folder and `pre-read.py` redirects a source read to its stub; both exist to *save* context and neither had ever been measured doing it.

## Method

```bash
core/tools/wos/session/reads                      # this project, all transcripts
core/tools/wos/session/reads --session <id>       # one session
```

A read's size is the `tool_result` that answers it, never the arguments that requested it — an offset/limit read of a 2,000-line file costs what it was served, and the interface-first gate exists precisely so the two differ. Subagent turns are excluded: they carry their own transcripts, and a worker re-reading a chain its parent already read is a different question.

## Results

| Date | sessions | reads | distinct files | served | re-reads | re-read chars |
|---|---|---|---|---|---|---|
| 2026-08-17 | 80 | 3,234 | 863 | 9,389k chars | 2,371 (73%) | 7,520k (80%) |
| 2026-08-19 | 86 | 3,510 | 873 | 9,943k chars | 2,637 (75%) | 8,033k (81%) |
| 2026-09-11 | 97 | 4,254 | 900 | 12,495k chars | 3,354 (79%) | 10,620k (85%) |
| 2026-09-14 | 89 | 4,126 | 873 | 12,233k chars | 3,253 (79%) | 10,340k (85%) |

**The population SHRANK, and the limitation below said it could not.** 97 sessions became 89 in three days, because `core/hooks/session/` prunes old transcripts — so a row is a window over what is still on disk, not a running total, and two rows are only comparable as shares. Nothing about the tree changed to produce the drop.

`ROADMAP.md` stays the most expensive file in the workspace on this reading — 119 reads, 905k chars, 2.3 per session, still ahead of `core/hooks/CONTEXT.md` (602k) by half again. The chain holds at 1.0–1.1 per session, so the 2026-08-17 verdict survives a month and a prune: **the list is the amplifier, the chain is not.** The two files above 1.0 that are not lists are `core/hooks/SPECS.md` (1.6) and `ISSUES.md` (1.3), which is the order the cut follows after this file.

By what was served (2026-08-17):

| What | files | reads | chars | reads per file |
|---|---|---|---|---|
| `CONTEXT.md` chain | 159 | 1,077 | 3,134k | 6.8x |
| other `UPPERCASE.md` (the lists) | 85 | 586 | 2,708k | 6.9x |
| source | 374 | 996 | 2,297k | 2.7x |
| writing (lowercase `.md`) | 79 | 236 | 1,091k | 3.0x |
| interface stub | 166 | 339 | 159k | 2.0x |

**The chain is not the amplifier, and that is the answer to the question as asked.** Its 6.8x is across 80 sessions — **per session it is 1.0-1.2x** for every chain file in the top of the list (`core/tools/CONTEXT.md` 1.1, `core/skills/CONTEXT.md` 1.0, `core/hooks/CONTEXT.md` 1.0, `brain/CONTEXT.md` 1.1). That is the gate working exactly as designed: one orientation per folder per session, not one per file touched.

**The amplifier is the list.** `ROADMAP.md` is the single most expensive read in the workspace —
**101 reads, 877k chars, 3.0 times per session**, more than twice the chars of any other file and three times the per-session repeat rate of the chain it is usually blamed alongside. Next is `code/aiwbot/ROADMAP.md` at 3.2/session and `brain/goals/workspace-os.md` at 2.3.

**Stubs are cheap and are being served.** 339 stub reads for 159k chars — 470 chars each against 2,300 for a source read — so the redirect is both live and paying.

## Are goal files dead weight? — 26 of 39 have never been opened

The `other UPPERCASE.md` row above is the second most expensive per file, and the wos list asked whether `brain/goals/` is part of that before anyone redesigned its fields. 2026-09-15, 88 sessions:

| goal files on disk | ever read | reads | chars served | reads per session |
|---:|---:|---:|---:|---:|
| 39 | 13 | 83 | 338k | 0.94 |

**And the 13 are not 13.** `brain/goals/CONTEXT.md` is 147k of that 338k and is the routing file the read gate demands, not a goal; `teaching-materials.md` is another 118k. Every remaining goal file put together is ~73k over 88 sessions — under 1k a session. The 26 never opened once are `burocracia-academica`, `career-ufrpe`, `corporal-expressiveness`, `cria`, `ecovila`, `exercise`, `hair`, `instituto`, `lih-dd`, `local-ai`, `make-in-time`, `pandeiro`, the three `paper-*`, `prompt-opt-automation`, `reading`, `rpg-isoroll`, `sleep-regularity`, `smartphone-addiction`, `spacemantics`, `spec-driven-development`, `startapps`, `travel`, `vipassana`, `voice`.

**Both downstream steps are refused on this number, and that is what closes the item.** A goal↔roadmap drift warning would scan every session to protect files no session opens, and a goal-format audit would redesign fields nobody reads — each is work aimed at a file that costs nothing to read. What the number does NOT say is whether those 26 are dead to *Lucas*: reads measure what an agent opened, and a goal he re-reads in his own head leaves no trace here. That half is a `/compass` question, not a check.

## Did cutting the list lower its read cost? — unanswerable, and it stays that way

Lucas, watching a session open all seven parts: *"we splited those to avoid reading too much, clearly the split wasn't enough."* Settling it needed ~2 weeks of ordinary sessions and a comparison of chars served for the whole `ROADMAP*` family, not the root alone. **Those two weeks are not available.** The parts lived seven days and the family is one file again (`cfe8833`, nine roadmaps become one), so the arm the comparison needs does not exist and cannot be had without re-splitting a file that is under its cap.

What the corpus does hold, read on 2026-09-11 over 97 sessions: the whole family cost **1,743k chars**, `ROADMAP.md` 1,127k of it, and every part shows 1.0–2.2 reads per session in its one week alive. A session really did open several of them, which is what Lucas saw. Cutting moves cost between family members, and nothing here shows it lowered the total.

## Session floor diet (2026-12-03)

Measured the fixed floor loaded per session / post-compaction (`chars / 3.6` tok per [`limits.env`](../hooks/limits.env)) while tightening `core/norms/*.md`, `AGENTS.md`, Top-6 root `CONTEXT.md` heads + routing sources, and Antigravity per-turn reminders:

| Surface | Before | After | Delta | Note |
|---|---:|---:|---:|---|
| `AGENTS.md` (every turn) | 4,779 chars (1,328 tok) | 3,836 chars (1,066 tok) | −943 (−19.7%) | 9 norms tightened + middle links compressed |
| Top-6 root `CONTEXT.md` | 35,069 chars (9,741 tok) | 29,742 chars (8,262 tok) | −5,327 (−15.2%) | Heads 4,154→2,254 (−45.7%); routing 30,915→27,488 (−11.1%) |
| `core/tools/test/workspace/CONTEXT.md` | 4,665 chars (1,296 tok) | 4,159 chars (1,155 tok) | −506 (−10.8%) | Head 888→382 (−57.0%) |
| Antigravity `SessionStart` reminders | ~615 chars/turn | 1×/conversation | −615/turn after turn 1 | `antigravity_policy.py` dedups per `conversationId` |

`hoist.DESC_LIMIT` remains at `360`: 4 nested git repos under `academy/papers/` hoist 253–316-char blurbs into root-tracked `academy/papers/CONTEXT.md`, so lowering `DESC_LIMIT` below `320` without editing nested repos would fail `test_no_routing_block_publishes_half_a_sentence`.

## Tool-output & gate diet (2026-12-03)

Measured across harnesses before `[session-carry]` (`core/tools/wos/session/trace --commands`, last 8 Antigravity transcripts >150 KB, Codex `session/context`, and `scratch/measure_gates.py` over 17 gate payloads):

- **Baseline volumes:** Claude Code (`18,882` calls / `100,394` stages) is led by `Read` (`18.36M` chars, avg `2,752`) and `Bash` (`16.12M`, avg `1,490`; `head` `6.72M` across `12,576` stages, where `1,053/1,075` = **98%** of recent `head` calls are `| head` pipes rather than file-peek workarounds). Antigravity (`2.72M` compact transcript chars): `read_file` `1.43M`, `run_command` `635k` (`0%` RTK), `SYSTEM_MESSAGE` `392k`. Codex (`21` sessions): `tool exec` `4.77M` (`68.1%`).
- **5-harness RTK & `git commit` guard (`b20260924-rtk-commit-false-ok`):** Wired [`bash-compact-rewrite.py`](../hooks/compact/bash-compact-rewrite.py) (`has_git_commit()` segment-aware shell parser via `shlex`) into Antigravity (`overwrite.CommandLine`), opencode (`args.command`/`cmd`), and Copilot (`modifiedArgs`), matching Claude and Codex. Live Antigravity `overwrite` added a **90-char** prefix (`A pre-tool hook changed the arguments of this tool call before it ran. Changed: CommandLine.`), so single-line `git status` (`81` chars avg) is skipped there.
- **Gate message compression:** Shortened the 17 lifecycle gates to 1–2 lines while keeping all gate tags and 1-batch unlock paths: **3,599 → 1,625 chars (−54.8%)** across the measured gate payload suite (`445 passed, 1 skipped` in `gates/` + `shims/`).
- **Chewer wrappers verdict — none added:** Both external panelists (`sol`, `sonnet-agy` via `delegate/ask`) and the `98%` `| head` finding ruled against new composite wrappers or blind `tool.execute.after` truncation.

## Transparent Read rewrite & Markdown LOD (2026-12-04)

- **159-session `interface-first-reads` audit:** Across `122` `.pyi → .py` session×file pairs (`203` stub reads; `77` stub-only = `38.7%` of `199` pairs), **94 (77.05%)** were followed by `Edit`/`Write` on that source (making the full read inevitable and the exit-2 block pure round-trip waste), while **28 (22.95%)** were read-only consultations (`12/28` bounded via `offset`/`limit`, leaving `16` unbounded). Top 8 RO `.pyi` stubs lacked docstrings (`8/8`) and stripped constant values (`7/8`), noted for future stubgen L1 work, while `<30%` RO rate kept the `.pyi` format intact and moved the win to transparent rewrite.
- **Transparent Read rewrite & `md-surgical-reads`:** [`dispatch.py`](../hooks/dispatch.py) now forwards `hookSpecificOutput.updatedInput` across Claude, Antigravity (`overwrite.Path`, live-verified on `SCHEMA.md` 18 KB → 21 lines and `roundup.md` 9 KB → 12 lines), Codex, opencode, and Copilot (`WOS_NO_READ_REWRITE=1` on Codex shell `cat`). [`pre-read.py`](../hooks/read/pre-read.py) rewrites unbounded `.py`/`.ts` reads to their current stub on call 1 (falling back to exit 2 in `full` scope or `WOS_NO_READ_REWRITE=1`), while [`md-read-lod.py`](../hooks/read/md-read-lod.py) + [`md_lod.py`](../hooks/read/md_lod.py) rewrite unbounded `.md` reads (`>=150` lines or `>=6 KB`, `CONTEXT.md`/`AGENTS.md`/`CLAUDE.md` exempt) to an ephemeral L0/L1 outline in `scratch_root()/wos-lod/` (`0.53–1.16 ms` on 15–19 KB docs; `20.6 ms` on 1.4 MB `pdi.md`; 2nd unbounded read unlocks `<=50 KB` and blocks `>50 KB`).
- **Mini paired A/B (`claude -p --setting-sources project`, `sonnet`, `n=1` per task, `Read,Grep`):** T1 (`core/hooks/SPECS.md`): OFF `4` turns, `1` Read (`1,792` chars), `1` block, `$0.0526` vs ON `4` turns, `1` Read (`2,816` chars), `1` block, `$0.0447` (both answered `SPECS.md:63` semantically; PT-BR phrasing tripped ASCII substring `'billed'`). T2 (`ISSUES.md` + `chain.py`) and T3 (`347 KB` `estatuto-regimento-geral.md`): both arms chose `Grep` (`0` `Read`s) and passed (`$0.0494→$0.0194`, `$0.0548→$0.0220` with warmed prefix cache).
- **TextFold verdict:** Multi-level LOD adopted as deterministic Python L0/L1/L2 (`0` LLM cost, `0` repo files); LLM-summarized TextFold rejected for live repo docs.
- **3-level LOD footer, AST on-the-fly fallback & paired A/B (`claude -p --model sonnet --tools Read[,Grep]`, `n=1` per task, 2026-12-04):** Moved LOD navigation to ephemeral wrapper footers in `wos-lod/` (via `code_lod.py` + `md_lod.py`) with opt-in `interface | summary | full` for `.py` (`0.79 ms` avg `ast.parse` on 198L `pre-read.py` vs `781.7 ms` `stubgen`, covering `158` stale + `15` absent tracked code files without touching git), `lod_pending` guard in `context-tracker.py`, and telemetry in `lod-events.tsv` (`session/reads --lod` + `scoreboard`). All 8 runs answered `4/4` tasks accurately with zero footer confusion:
  - **T1 (`md_lod.py`, RO constants + funcs, `--tools Read`):** OFF `3` turns, `1` Read (`6,263` chars, `$0.0451`) vs ON `5` turns, `2` Reads (`2,254` chars, **−64.0%**, `$0.0231`) — followed footer `interface` (`867 B`) → `summary` (`1,283 B`) and stopped without opening `full` (`5,750 B`).
  - **T2 (`bash-compact-rewrite.py`, internal `has_git_commit()`, `--tools Read`):** OFF `3` turns, `1` Read (`7,966` chars, `$0.0791`) vs ON `6` turns, `2` Reads (`9,058` chars, `+13.7%`, `$0.0857`) — skipped `summary` and went `interface` (`1,040 B`) → `full` (`7,298 B`).
  - **T3 (`core/hooks/SPECS.md` 16.7 KB, `--tools Read`):** OFF `3` turns, `1` Read (`16,956` chars, `$0.0542`) vs ON `4` turns, `2` Reads (`14,562` chars, **−14.1%**, `$0.0372`) — read `summary` (`1,625 B`) then surgical slice (`offset=32, limit=66`).
  - **T4 (`60 KB` `transformers-guia-acessivel-slides.md`, `--tools Read,Grep`):** both chose `Grep` + bounded `Read` (`0` LOD events; OFF `2,178` Read chars `$0.0647`, ON `4,341` Read chars `$0.0308` with prefix cache).

## CONTEXT.md hygiene & unversioned interfaces (2026-12-04)

- **Generated stubs unversioned:** Moved `**/*.pyi`, `**/*.d.ts`, `**/*.dart.api`, and `**/*.texif` out of git across the root workspace (**527** stubs) and **16** clean nested repos (**643** stubs; **1,170** total; `.csvif`/`.tsvif` stay tracked for their hand-authored `description:`), while retiring disk `.pyi` in favor of `code_lod.py` AST (`0.79 ms`, eliminating `NO INTERFACE` spam and `~780 ms` `stubgen` per Python edit).
- **`CONTEXT.md` routing hygiene (`143` tracked files):** Dropped the `Interface` column (`93` tables), deduplicated `` [`file`](file) `` → `` `file` `` (`1,072` rows), stripped redundant `<name> — ` prefixes (`182` rows), and lowered `hoist.DESC_LIMIT` `360 → 240` (`47` root sources + `4` paper blurbs tightened to `0` truncations):

| Surface | Before | After | Delta | Note |
|---|---:|---:|---:|---|
| All `143` tracked `CONTEXT.md` | 340,591 chars (94,609 tok) | 278,890 chars (77,469 tok) | −61,701 (−18.1%) | Routing tables: 242,471 → 180,770 chars (**−25.4%**) |
| Top-6 `CONTEXT.md` | 25,635 chars (7,121 tok) | 23,734 chars (6,593 tok) | −1,901 (−7.4%) | 5 root-tracked ones: 22,727 → 20,826 (−8.4%) |

## Unified 2-level on-demand rich LOD (2026-12-07)

Retired `interface-stubs` (`stubs.py`, `postedit/interfaces.sh`, `stub_signals`) and unified all 6 families onto 2-level on-demand rich interfaces in `wos-lod/` (`code_lod.py` + `lod_extractors.py` + `lod_tabular.py` + `md_lod.py`), fixing the false cache hit (`0.883 → 0.033 ms`) and eliminating `323–759 ms` per-edit `tsc`/`stubgen` subprocesses. Over 100 `.py` files in `core/hooks/`, rich summaries averaged `14.8%` of full size (`690 B` vs `5,242 B`, only `+402 B` over bare stubs while removing the extra `interface → summary` turn); over 100 `.js`/`.ts` files, `52%` documented defs with `//` comments above vs `1%` JSDoc:

| Type | Sample | Full | Rich LOD | Delta | Cold gen | Cache hit |
|---|---|---:|---:|---:|---:|---:|
| `.py` | `pre-read.py` | 4,128 B | 697 B | −83.1% | 0.64 ms | 0.033 ms |
| `.js` | `wp-helpers.js` | 9,205 B | 2,188 B | −76.2% | 0.53 ms | 0.026 ms |
| `.ts` | `assemble.ts` | 3,239 B | 1,270 B | −60.8% | 0.39 ms | 0.035 ms |
| `.dart` | `main_screen.dart` | 2,695 B | 1,140 B | −57.7% | 0.40 ms | 0.032 ms |
| `.tex` | `pda.tex` | 5,805 B | 665 B | −88.5% | 0.31 ms | 0.036 ms |
| `.tsv` | `entregas.tsv` | 9,399 B | 989 B | −89.5% | 0.33 ms | 0.109 ms |
| `.tsv` (54 MB) | `scoreboard.tsv` | 54.2 MB | 735 B | −99.999% | 16.57 ms | 0.040 ms |
| `.md` | `ROADMAP.md` | 16,032 B | 1,332 B | −91.7% | 0.28 ms | 0.023 ms |

## Transparent `CONTEXT.md` injection (2026-12-07)

Measured `context-chain` retries (`scoreboard.tsv` + Claude/Antigravity transcripts) and `CONTEXT.md` sizes (`n=755`): `context-chain` caused `3,764` blocks (**85.7%** of all lifecycle blocks; `5.36%` of fires in `full` vs `2.50%` in `nearest`). In the pure `nearest` era (`>=2026-12-04`), **37/44 (84.1%)** blocks followed a prior read in the same subtree (**33/33 = 100%** of Antigravity `edit_file` blocks, incl. 17 parallel-batch repeats; 4/11 Claude), while **7/44 (15.9%)** were cold writes/Bash (wasting `19,571` Antigravity + `10,588` Claude edit-payload chars). Across `755` `CONTEXT.md` files, median full size is `1,437 B` (`p90` `4,029 B`, **95.4% `<= 6,000 B`**, max `46,776 B`; head-only median `337 B`).

Shipped hybrid D3 (`setting context-inject on`, default under `nearest`, critic-reviewed via `claude-medium`):
- **D1 (`PostToolUse:Read` in `context-tracker.py`):** delivers nearest `CONTEXT.md` once (covering LOD-rewritten reads) via `additionalContext` on Claude/Codex/Copilot, unwrapped `output.output` on opencode, and atomic `agy_post_ctx` spool + `PreInvocation` drain (with deferred `seen`) on Antigravity; files `>6 KB` send head + surgical `from line N` pointer.
- **D2 (`PreToolUse:Write/Bash` cold write):** keeps `exit 2` (no blind writes) while embedding `CONTEXT.md` once in `stderr` and unlocking next-turn retry without an extra `Read`.
- **Dedup & race guards (`chain.py`, `precompact-wipe.py`, `session-prune.py`):** kernel-atomic `O_CREAT|O_EXCL` `ctx_inject` claim (`12`-way concurrent proof), `1.5s` parallel-batch grace (`inject_pending_in_batch`) preventing sibling blind writes or duplicate bodies, pre-claim on explicit `Read(CONTEXT.md)`, and compaction wipe.

## What changed

- **This is the measurement behind cutting the list.** A line removed from `ROADMAP.md` is not removed once; at 2.5 reads per session it is removed 2.5 times per session, forever. The drain on 2026-08-17 took the file 971 → 828 lines in one sitting.
- **It is also the instrument that replaced the repo size target** (2026-09-11). The target counted files and lines; this counts what a session is served, and the two disagree — a skill body is ~2 tokens at turn 1 while the gate-mandated `CONTEXT.md` chain is 43% of every char served.
  What gets cut is now read off the top of this list.
- The `CONTEXT.md`-chain-is-expensive suspicion is retired for the second time, now from the read side rather than the growth side (`context-window.md` measured it at 4.6% of growth).

## Limitations

- **Chars, not tokens.** No per-turn ratio is available for a single `tool_result`, and writing and source do not convert at the same rate. Compare shares, not totals.
- **Population is every transcript still on this machine**, which prune makes smaller as well as larger: shares are comparable across rows, totals are not (demonstrated 2026-09-14, 97 → 89).
- **A re-read is not automatically waste.** The same file at turn 3 and turn 300 may be an honest re-grounding after compaction; this measurement cannot see compaction boundaries.
- **Subagent reads are excluded**, so a workflow that fans out looks cheaper here than it is.
- **`Read` only.** A file pulled in by `grep`, `cat` through Bash, or a hook payload is invisible to this lens even though it lands in the same context window.
- **The first run of this instrument was wrong, and its own test caught it** — `'ROADMAP.md'.isupper()` is `False`, so every list read was filed under `prose` and the most expensive file in the workspace hid inside the largest bucket. The numbers above are the corrected run; the discipline that produced the check is [`SPECS.md`](SPECS.md) § The corollary the cost work paid for twice.

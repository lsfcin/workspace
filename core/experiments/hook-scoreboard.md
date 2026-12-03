# hook-scoreboard
> Which features ever actually fire, and which of those ever actually block anything?

82 features are declared and switched on, and not one has ever been counted. Every cut is therefore a guess and every kept rule is paid for on faith ([/ROADMAP.md](../../ROADMAP.md) § Measurement). This is the cheap half of the ablation: before asking *what does the workspace cost without X*, ask whether X has ever done anything at all.

## Method

```
core/run tools/wos/features --scoreboard
```

Two counts per feature, recorded where each is knowable and nowhere else.
[`core/hooks/feature_law.py`](../hooks/feature_law.py) `is_enabled()` records **fired** — it is the one function every switched feature of every group passes through.
[`core/hooks/dispatch.py`](../hooks/dispatch.py) records **blocked**, because it is the only place that sees a gate's exit code; the feature it counts against is declared in [`core/hooks/gates.txt`](../hooks/gates.txt) § feature.

The store is `core/scoreboard.tsv`, gitignored and per machine, one row per event, aggregated on read. The suite sets `WOS_SCOREBOARD` at [`conftest.py`](../tools/test/conftest.py) and so stays out of the measurement — one unguarded run wrote 47,000 rows, which would have made a two-week reading a recording of pytest.

**The measurement is the pair, never either column alone.** A feature that fired ten thousand times and blocked nothing is either guarding something nobody violates or guarding nothing, and the registry cannot tell those apart. `-` under blocked means the feature does not block by declaration;
`0` means it does and never has.

**A THIRD READING OF `fired` HIGH / `blocked` 0, found 2026-09-21 and the one this pair cannot see: the gate is aimed at a shape its subject does not have.** `issues-gate` read 937 / 0, which looks like the first case — a rule nobody violates. It was neither. Its matcher wanted `## b<id>` headings and every `ISSUES.md` in the workspace is written in bullets, so it had never had anything to match and could not have blocked whatever anyone wrote. Nothing in the two columns says so; it took opening the regex. **So a `0` is a question for the reading, never an answer** — before a feature is cut for never blocking, check that it can see its subject at all, because a cut made on this evidence would have deleted a gate whose only fault was aim.

## Results

| Date | Window | Features fired | Never fired | Blocks recorded | Notes |
|------|--------|---------------|-------------|-----------------|-------|
| 2026-09-14 | instrument landed | — | — | — | clock starts; the first reading is owed after two weeks of ordinary use |
| 2026-12-03 | `2026-09-14..2026-12-03` | 107 declared (+9 retired) | 0 | 4,275 lifecycle blocks (1,587,688 events) | first full reading; all 107 declared features fired ≥1 time |

**2026-12-03 breakdown (first reading):**
- **Lifecycle blocking gates (11 in `gates.txt`):** all 11 blocked ≥1 time (`4,275` total). `context-chain` = **3,663 (85.7%)**; `first-line-comment` 148; `line-limit` 115; `branch-lock` 114; `interface-first-reads` 77; `facade-discipline` 73; `pdf-twin-reads` 43; `memory-gate` 21; `issues-gate` 11; `handoff-gate` 9; `spec-read-gate` **1**.
- **`context-head-budget` (620,933 fired / 0 found = 39.1% of all events):** `entropy-dashboard.py` calls `check_misplaced_answer()` for every tracked file, and `entropy_context.py` asks `feature_law.is_enabled()` before checking `path.name != 'CONTEXT.md'`. It also never calls `scoreboard.record('context-head-budget', 'found')`, even though **24** `CONTEXT.md` files currently trip the warning (`limits.env`).
- **`spec-read-gate` (13,510 fired / 1 blocked):** `STATUS_RE` (`^status:`) misses inline `spec-version: 0 status: locked` in `code/aiwbot/frontend/SPECS.md`, misclassifying **8 of 9** `locked` modules as `draft` (leaving only `code/spacemantics/dsl` armed out of 150 `code/` modules: 77 `none`, 63 `optout`, 9 `draft`, 1 `locked`).
- **Blind spots & retired keys:** 11 non-dispatch `blocks` features (commit-side `pre-commit` gates + CLI `write-approval` / `publish`) structurally read `0` here. Only 3 of 18 non-norm `advises`/`warns` features call `record(..., 'found')` (`heredoc-gate` 1,032, `retired-tokens` 298, `web-retry` 12); the other 15 show `0` due to missing instrumentation. Nine retired keys remain in `core/scoreboard.tsv` with `?` enforcement (`gitflow-gate`, `branch-gate`, `panel`, `skill-mirrors`, `foundry`, `iso-visual`, `gmail`, plus two retired mail/bot aliases).

## What changed

- **2026-09-14:** asking every row in [`core/hooks/gates.txt`](../hooks/gates.txt) to name its feature surfaced three unswitched gates (`checks/pre-edit.py`, `facade/facade-scan.py`, `facade/facade-tracker.py`), now wired.
- **2026-12-03:** `context-chain` accounting for 85.7% of all lifecycle blocks motivated landing `setting context-chain-scope nearest` as default (`core/profile.txt`). Filed `spec-read-gate` inline `status: locked` and `core/tools/wos/spec/scan` (`parents[2]`) in [`ISSUES.md`](../../ISSUES.md). Pending Lucas's OK: fix `context-head-budget` loop/recording, wire `found` on noisy advisors or cut silent reminders, and strip retired keys from `core/scoreboard.tsv`.
- **2026-12-03 (Fase 2):** Closed P1 bugs (`spec-read-gate` & `spec/scan` inline `status: locked` header match + `parents[3]`, raising detected `locked` modules `1 → 17`; `entropy_context.check_misplaced_answer` filters `CONTEXT.md` before `feature_law.is_enabled()` and records `found`; `antigravity_policy.py` runs `SessionStart` once per `conversationId`) and stripped 12,798 retired rows (9 keys) from local `core/scoreboard.tsv`.

## Limitations

- **One machine, and it is Lucas's.** The store is per clone by design, so this measures how *he*
  works, not how the workspace behaves. A feature that never fires here may be load-bearing on the
  other clone.
- **`fired` is a consultation, not an action.** It counts a feature being asked whether it is live.
  A gate that runs and finds nothing to say still fired, which is exactly the population the
  `blocked` column exists to split — but only for gates that block, and only through the dispatcher.
- **A commit-side gate's blocks are not counted.** `pre-commit` refuses by raising `Blocked` in its own pipeline, which this does not reach; only the lifecycle gates in `gates.txt` report blocks.
- **Three gates cannot be attributed at all** — the `-` rows above. Their blocks are recorded nowhere, so this undercounts, and the fix is to wire them rather than to adjust the number.
- **It cannot say whether a rule is worth keeping.** A feature that never fires may be cheap insurance against something rare. This narrows the question; the ablation answers it.

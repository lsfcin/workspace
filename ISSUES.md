# Workspace issues
> Open workspace defects; project defects belong in their owning ISSUES.md.

Delete resolved issues only with matching passing regression proof. Tools own measurements (core/SCHEMA.md). (MM-DD) = agent-observed, 2026; `audit` = 12-21 orchestration audit. Waves: core/ROADMAP-orchestration.md.

## Open

### Delegation (O1)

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
- `delegate/ask` cannot attach images; PNG paths went as prose. `b20261117-panel-images`
- Panel answers reach Lucas without domain check (UFAPE PDF cited as UFRPE, 11-13). `b20261113-panel-domain-check`
- Panel blocked on CPF: `secret_law.redact` first. `b20261116-panel-pii`
- Panel workers lack web: Codex and argon failed a public URL (11-23).
- `artifact` copy lacks `brain/` and skill mirrors; `verify.py fast` fails there (11-26).
- `core/state/pools.tsv` keeps `claude-code` at `0%` (`source: seed`, 2026-12-15) without a live sampler, skewing `ask plan` routing.
- `delegation.py:137` silently drops contract `##` headings other than `## Context` and `## Last Failure`; inside `produce.py` sandbox copies, Claude/AGY hooks write `.zcode/`, `core/state/fires.tsv`, `claude_ctx_seen_*` and entropy checks touch `.wos/{doc,map,sym}.tsv` + `core/scoreboard.tsv`, triggering false `outside write_paths` failures [src: agent 2026-12-22].

### Telemetry, identity (O0)

- Worker peak only for claude/opencode in `worker-context.tsv`; codex (`sol`) and agy log `-`, losing context grade; try `agy --output-format json` (usage, `num_turns`; 12-19/21).
- `pools.tsv` keeps `codex`/`claude-code` at `source=seed` (no Codex/Claude `rate_limits` readers); snapshots never expire after `resets_at` (12-15).
- `take` hardcodes `100k/130k`; `limits.env` says `60k/140k` (audit).
- Cross-repo calibration loses `session_id` (`close/cleanup.py`; `context_score.py` reads root only; audit).
- `wrapper.register()` on AGY mixes parent/subagent `session_id`: child overwrites ancestor PID (12-08).
- Codex under Claude inherits `CLAUDE_CODE_SESSION_ID` before `CODEX_THREAD_ID` (11-25).
- Unknown if Codex `session_id` is `CODEX_THREAD_ID`; pre-commit keys on env var, dispatcher gate does not. `b20261110-codex-session-id`
- `session_id` change on resume orphans the lock (`isoroll-content` stuck until `claim`; 11-30).
- Roundup stats/cost missing (Lucas, twice): only Claude delivers Stop (`close-report`; 11-23).
- `roundup:203` calls `identity(session)` without an agent name; `handoff.py:27` always raises when a session is present (swallowed at `roundup:204`), leaving `soaking-fires` at 0 fires [src: agent 2026-12-22].

### Harnesses, hooks (O3)

- Channels the model never sees (audit): AGY drops post Write/Edit; Codex skips dispatch on error (no `web-retry`); Copilot/OpenCode pre-tool informs invisible; duplicate Copilot `rtk` hook; OpenCode `spawnSync` has no timeout (repro: failed web call in Codex and pre-tool notice in Copilot/OpenCode → check model transcript).
- `lock-gate.py` resolves all write targets against the last `cd`, so `echo x > ISSUES.md; cd /tmp` resolves to `/tmp/ISSUES.md` (12-21).
- `checks/web-retry.py` hears only Claude Code (`PostToolUseFailure`). `b20261121-web-retry-shims`
- `dispatch.py` ~224 ms/Bash (subprocesses): go in-process before Rust (12-15).
- Git wrapper misses Copilot: `-p` skips hooks outside `trustedFolders` (needs Lucas's OK); `ancestors()` empty off Linux. `b20261124-git-wrapper-harnesses`
- No headless: ZCode 0.16.3 `--prompt` `Model config is missing`; `pi -p` 402 ollama cloud (use OpenRouter); DeepSeek Windows `.exe` only (11-20/24). `b20261120-zcode-headless-no-model`
- `core/harnesses.txt` lacks copilot despite `core/hooks/copilot/` and shim test. `b20261120-harnesses-no-copilot`
- Untested opencode post-call gate: after-hook drops shell. `b20261110-opencode-post-gate`
- Antigravity lifecycle hooks start at HOME, relative `core/run` fails; prove dispatch from HOME. `b20260925-antigravity-hook-cwd`
- Recheck Codex parity audit (`outputs/codex-audit-20261102/`). `b20261102-codex-parity`
- Feature names opencode-plugin/antigravity-hooks diverge from harnesses.txt and adapter path. `b20260916-harness-names-four-ways`
- Empty .git/.codex/.agents/.aws dirs after Codex runs (10-07). `b20261007-empty-git-dirs`

### Processes, sessions, branches

- `codex app-server-daemon` outlives days: `session/reap:119` ignores `systemd --user`/`<defunct>`, not run at close; add `reap --kill-orphans` to `roundup` (12-16). (O4)
- Premature `systemd-oomd` kills (`SIGTERM -15`) during parallel Codex + Claude workers: `worker_guard.py:30,178-180` already checks `MemAvailable` (cap 4 workers), but reserves only 512 MB against 2–4 GB actual usage, checks run outside the guard/cgroup (`sandbox.py:215`), workers share desktop `app.slice` without `wos-workers.slice` (`MemoryHigh` throttle), and host `systemd-oomd`/zram/swap thresholds fire aggressively [src: agent 2026-12-21]. (O1)
- `memory-reminder` mixes active CLI/Codex daemon with idle; filter CPU/mtime (12-03).
- Agent `&` without deadline: use `systemd-run --user --collect -p RuntimeMaxSec=` (11-26).
- aiwbot leaks RAM (3.7 GiB/2h); `MemoryMax=1G` restarts; cause open (11-26).
- Playwright Firefox exceeds 2 GiB (`wos-worker`), OOM (~230 MB RSS): raise cap or use Chromium (12-04).
- Exit 137, no trace: pre-commit suite (11-10), roundup. `b20261110-exit-137`
- `BRANCH LOCK` cites `take`, not `wos/note <repo> <file> <text>` (12-04).
- `handoff --take` (name) vs `wos/take` (path): unify resolver (11-26).
- Outbox offered instead of used (`/inbox`): refine `core/norms/improve.md` (11-25).
- Loose threads (11-26): orphan token; secret×INBOX; `codex-git-write/e2e.sh` RO; section 7 late.
- "Lucas decides" choice built with no answer or "Decidido sem perguntar" line (apptime `82cdec2`). `b20261106-handoff-unanswered`
- "O que tem pela frente" answered from half a ROADMAP (only 🟡/🔴). `b20261106-partial-roadmap-read`
- Commit citing `Bnn` skips ISSUES check (`3747fb3`, fixed up in `e5f13a1`). `b20261106-commit-cites-missing-bnn`
- "Awaiting OK" proposal survives only as summary; handoff should point to exact text. `b20261117-handoff-proposal-text`
- `handoff-gate` treats any `outputs/handoff-*.md` as handoff, blocked panel output. `b20261110-handoff-gate-prefix`
- Entropy report's safe-to-delete branches age mid-session; recheck ancestry at deletion. `b20260914-branch-list-snapshot`
- Rewriting an old INBOX snapshot overwrites concurrent captures; only the bot locks (f11a2334). `b20260921-inbox-writers`

### Gates: context, write, type

- First-line gate blocks work files: scratchpad prompt (11-09, 11-20), `outputs/`. `b20261109-first-line-gate-workfiles`
- Context gates cost a round-trip per tree (6 refusals in one triage). `b20261109-context-gate-round-trips` (O3)
- Read-before-Edit pushes to ungated path: apptime l10n via python heredoc. `b20261106-read-gate-pushes-heredoc`
- Read gate re-demands read CONTEXT, incl. native Codex; test_b20260831_silent_stub_gate.py. `b20261014-read-registration`
- Read gate charges the same CONTEXT twice inside code/wos. `b20260916-read-gate-charges-twice`
- `bash-context-gate.py` demands subtree context for binary metadata tools (`pdfinfo`). `b20260925-gate-binary-readonly`
- UNGATED WRITE misattributes paths after `cd`; reads literal `$S/file` as path (10-16). `b20261017-ungated-write-cwd`
- Retired-token substring match rejects valid words, incl. a cited title (09-26). `b20261014-retired-substrings`
- Type gate refuses .json cache dirs; rastro-da-banca used first-line TSV; formalize. `b20261030-type-gate-api-cache`
- Private-repo fiscal-id exception conflicts with secrets rule; bypass debt casinhas fa7244e. `b20261014-private-pdf-policy`
- Verify transcript redaction of the Canva session's auth-code pattern. `b20261014-transcript-redaction`
- Stubs due: `docs-ufrpe`, `virada`, `apptime`, `2027-CHI-avdspace`, `2027-ICLR-dobra`, `spacemantics`; `pls-pix`/`wos-ablation` have local blurb (12-04).

### Routing, CONTEXT, entropy, verify

- Routing sync creates `CONTEXT.md` in gitignored `studies/_shots/`, charged by Read gate (12-01).
- `routing()` re-syncs only the immediate parent (`generators.py:43-44`); climb to CONTEXT.md ancestor (11-24).
- `context_synchronizer.py code` wrote `code/wos/CONTEXT.md`; skip `WORKSPACE_MARKERS` (11-23).
- context_synchronizer lists nested repo's ignored segredos.env, wants a first line. `b20261118-routing-nested-ignore`
- Shell-created dirs skip routing until a later commit (ai4good/artefatos, ce4d4ab7). `b20261014-routing-cloned-dirs`
- Stale academy routes: `capd/CONTEXT.md` diverges; `lab/`, `students/` lack CONTEXT.md; `students/`, `cv/` untabled. `b20261116-academy-routing`
- File-description lookups disagree on repo roots (frases.json, jsconfig.json); bypass e106d95 needs regression. `b20261014-nested-file-description`
- Skill mirrors lag `claim`/`switch` until `sync-skills` (11-25).
- `session/context` dumps `-tmp-describe-*`; `gforms.md` breaks naming pattern (11-25).
- `is_twin` accepts only `../<stem>.pdf`; add .doc/.docx (`test_pdf_twin.py`; 11-26).
- `verify fast` checks whole tree: parallel `docs-ufrpe` commit gave 13 false failures (11-25).
- Two verify-fast failures in deleted tests (11-17); recheck no intermittency. `b20261117-verify-intermittent`
- `core/run -m pytest` fails "can't open core/-m" (11-10). `b20261110-core-run-module`
- Expanded hook-link verification slows duplication check. `b20261014-verification-latency`
- rtk rejects supported search flags. `b20261014-search-flags`
- `test_a_rebuilt_target_settles_in_one_pass` rebuilds real code/wos, dirtying later runs. `b20260923-publish-test-real-target`
- `entropy_context.check_truncation` flags any literal ellipsis. `b20261003-check-truncation-ellipsis`
- `line_counts.py`, `entropy_crowding.py`, `entropy_context.py` print double-negative NOT REFUSED. `b20261002-hook-warning-vocabulary`
- Footnote `[[14]]` counted as broken wiki-link (docs-ufrpe). `b20261113-entropy-footnote-wikilink`
- Nested `ISSUES.md` keep old entropy block; drop `*/ISSUES.md` from `core/hooks/generated.txt` (09-20, 11-19). `b20260920-quiet-repo-entropy`
- scoreboard.tsv is append-only; test markers pile up in core/state. `b20260922-state-stores`
- Other machine's scoreboard keeps old keys inbox-nudge/compass-nudge/publish-nudge. `b20260920-scoreboard-keys`
- Goal backlogs duplicate roadmaps: rpg-isoroll painting in Foundry vs content ROADMAP D8. `b20260929-task-roadmap-boundary`
- Ignored outputs/.drafts/tmp do not sync across machines; ai4good-git-retro-opus.md lost. `b20260924-drafts-sync`
- `core/refs/REFS.md` at char cap; promote assessed items to `.yaml`. `b20261120-refs-at-cap`

### Git, publish, naming

- Pre-commit says `core/hooks/brain` is ignored on re-stage, `git check-ignore` says no; suspect `brain/.gitignore`. `b20261120-brain-hooks-staged-as-ignored`
- Partial commit regenerated AGENTS.md with another session's staged norm (10-26); extend test_partial_commit_staging. `b20261030-partial-norm-staging`
- Brain stats left unstaged; path-only commit desyncs index (5961a25, eeba4ab, 51ba029). `b20261014-brain-stats-staging`
- Root pre-commit omits nested repos: teaching files can be silently deleted. `b20260925-subrepo-tracked-deleted-sentinel`
- 173 publish orphans (2,681 lines); `/publish` wants zero (`publish/repo --orphans`). `b20261120-publish-173-orphans`
- `_present` subtracts target gitignore, so a newly refused file is never removed. `b20260917-refused-file-never-removed`
- publish `--check/_same` ignores generated blocks, passing a corrupted one. `b20260917-check-blind-to-stale-block`
- Public prose cites private paths (brain/, academy, code/ROADMAP-spec-drive). `b20260917-crossed-prose-broken-pointers`
- foundry/iso-visual/prof cannot cross, registry crosses verbatim, so unswitchable (AD-14). `b20260917-private-skills-unswitchable`
- Keys google-auth/notes-notion/link-shortener/wazip/video-text/asset-inspect/vpn-cin carry vendor names. `b20260915-feature-names-carry-vendors`
- Feature `bot` vs tree code/aiwbot naming. `b20260917-bot-directory-keeps-vendor`
- SCHEMA's underscore-template rule has no checker; teaching/structure/templates unmarked (AD-16). `b20260918-template-naming`
- Pending renames: shim→adapter, drift→divergence, corpus→tracked files, crowding→files per folder, drain→empty, sweep→scan, whitelist→allowed list. `b20260923-vocabulary-queue`

### Web, Google, Drive, cfpages

- `web/fetch`: UFRPE omits intermediate cert (RNP ICPEdu), stalls curl UA; ship `verificar.py` bundle. `b20261119-census-tool-gaps`
- Fetch fallback reads GitHub sign-in chrome, not raw README, and counts no text as ok. `b20260921-fetch-fallback`
- No working paper search: Semantic Scholar 429, arXiv timeout. `b20260913-paper-search-has-no-arm`
- `web/shoot` serves only the page dir and reads query as path; docs-ufrpe viewer needs parent root, `?doc=`. `b20261117-shoot-root-query`
- Google tokens expire per service, each needing browser; `gslides preview` needs drive token; Testing app expires ~12-01. `b20261109-google-token-per-service`
- `gmail attachments` fails without Anthropic API key. `b20261113-gmail-attachments-key`
- Mail fetch: 50 unread, one page, no query; misses DocuSign PDFs, long names (10-17–28). `b20261024-mail-search-attachments`
- `gdrive download` fails on `:` in names (`Errno 22`); use `attachments_util.safe_name`. `b20261130-gdrive-colon-name`
- Calendar ranges empty for cin/ufrpe; tell empty from failure. `b20261030-calendar-range-auth`
- Drive write token failed twice in one session; test refresh apart from reads. `b20261030-drive-write-token`
- Drive search caps at 20; gsheets/Drive `list` lack pagination (10-26). `b20261030-drive-search-pagination`
- `cfpages secrets --push` sets production only; preview lacks secrets; token scope understated. `b20261104-cfpages-preview-secrets`
- `cfpages check` does not test the 302. `b20261106-cfpages-check-302`
- `cfpages publish` keeps artifacts removed at source (`5-demonstracao-poster.md`). `b20261119-publish-orphans`
- Editing `disciplina.md` behind graded site makes `publish` refuse; pull or merge per student. `b20261113-cfpages-pull-colisao`
- Named-link checks accept targets the renderer cannot resolve (ai4good/brw). `b20261024-links-target-resolution`
- `progressao.md` § Lado da comissão contradicts its duplicity rule (George). `b20261116-capd-duplicidade`

### PDF, media, slides, machine

- FLC (Foundry client, NVIDIA via ~/.local/bin/rtx-apps) is X11-only: Xwayland copies its window on the Intel GPU and slows isoroll benches; next try is Foundry's maximum framerate at 60. Blank FLC window: read journalctl -k | grep -E 'Xid|GSP' before rebooting (the card died once, 12-14, driver 595.99). [src: agent 2026-12-21]
- pymupdf makes a stray crest digit a title (`# 0`, `# 8`); 45 fixed by hand in docs-ufrpe. `b20261124-pdf-crest-title`
- docs-ufrpe batch: twins/.docx want first line; revoked norm fires finished work; public CNPJ trips secrets law; `docling` >10 min vs `pymupdf`. `b20261111-docs-ufrpe-lote`
- Plan mode: pdf-gate blocks twinless PDF (twin is a write); twin in scratchpad; after generating a fresh twin, `pdf-gate.py:99` still demands a retry. `b20261110-pdf-gate-plan-mode` (O3)
- PDF gate demands twin for script-compiled TeX without .texif. `b20261030-compiled-pdf-detection`
- PDF conversions overrun; low-confidence pages inflate audit refs (09-25–10-09); `--describer none` still hits OCR/URL (`pdf_meta.py:125`) and `pdf_twin.py:98` wipes `img/` before success. `b20261014-pdf-conversion-audit` (O3)
- Python scripts opening PDFs escape command-text detection. `b20261014-pdf-script-read`
- Marker/MinerU/Surya children keep VRAM after failure. `b20260925-gpu-orphan-vram`
- `video_media.transcribe()` returns `""` on any exception; short speech unnoticed. `b20261121-video-speech-cut`
- `slides text` writes despite its name; expired grant blocked reads. `b20261024-slides-command-auth`
- gslides lint flags inherited placeholders "off the slide" (techedu 111, ai4good 62). `b20261116-gslides-lint-placeholder`
- gslides previews land in workspace root; private decks lack authenticated export. `b20261014-slides-preview-export`
- `deck_sample.render_sample_images` starts a renderer per page. `b20261014-slide-sample-batch`
- Presentation generation reads JSON, not design-system tables. `b20261014-theme-input`
- Slide refs: inconsistent classification, generic descriptions. `b20261014-slide-ref-metadata`
- `phone/adb prefs` ignores `.bak`, reads truncated XML after install; `--open app` opens nothing. `b20261106-adb-prefs-bak`
- Missed tools: downloads omits `chat/wazip` for WhatsApp zips; faster-whisper without `libcublas.so.12` uses CPU. `b20261116-tool-discovery`
- Scheduled disk cleanup needs a tool absent from the tree; SETUP omits it and models/ symlinks. `b20261024-disk-cleanup-install`
- Claude memory symlink targets absent brain/memory; drop it. `b20261024-retired-memory-pointer`

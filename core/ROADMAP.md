# Core Library Roadmap

> Agent-library work; workspace work and list policy: [/ROADMAP.md](../ROADMAP.md).

Contract: [SCHEMA.md](SCHEMA.md). Goal: [[spec-driven-development]]. Evidence: [refs/REFS.md](refs/REFS.md).

## Open

Each item: what. Why: reason. → done when.

### Repo and tooling health

- **🟢 [test-suite-audit] Verification suite, ~1,800 tests** (Lucas, 2026-12-15) — prune and update specs, cover new control-plane parts. Why: legacy checks may no longer match invariants. → fast/full suites pass with measured runtime drop.
- **🟢 [graphify-audit] Graphify use and cost** — assess use, cost, value. Why: Lucas questions its overhead (INBOX 31 Oct). → Lucas reviews evidence before retention/removal.
- **🟡 Dependency checks** — shared install checks; assess spreadsheet support before adding packages (refs/REFS.md [dependency-provenance]). Why: feature switches do not prove installation. → a missing dependency gives a single diagnosis.
- **🟡 Skill size and reading cost** — cut repeated/ambiguous/costly steps. [prompt-audit] captured cross-provider audits (refs/REFS.md), keeping active checks. [authored-drafts] account for missing ai4good-git-retro-opus.md (2-Nov report: 627 lines); cut authored drafts, no vendored exemption; ../ISSUES.md [b20260924-drafts-sync]. Why: repeated skill reads (Lucas, 25 Aug). → steps earn their reading cost.
- **🟡 Skill discovery outside the workspace** — reachable or explicit failure. Why: HOME sessions silently lack project-scoped commands (18 Aug). → Lucas gets the skill or a refusal; trust cost of global links reviewed.
- **🟡 [cross-harness-delegation] Every feature works on every harness, and delegates from any** — delegation and hook parity: [ROADMAP-orchestration.md](ROADMAP-orchestration.md). One map (Lucas, 2026-11-24): `core/harnesses.txt` gets a column per feature (skills/hooks/session-id/git-wrapper/headless/workers), citing the proven CLI version (flagged at close on bump). [codex-parity] recheck `../outputs/codex-audit-20261102/auditoria.md`. [r-cli] memory portability. [pstack] invariants/throughput. [context-evidence] no invented cutoff. [model-regression] pin versions/effort/settings. Why: agnostic, unproven. → every cell proven or linked to ISSUES; checks green.
- **🟡 /inbox consumes the Brain handoff** (Lucas, 2026-11-25) — `core/skills/inbox.md`: per batch run `core/run tools/wos/handoff --take brain` once per session (none pending is fine; reuse if taken; not `wos/take` ownership); sync mirrors. Why: skipped by hand. → a fresh /inbox session takes it unprompted.
- **🟡 Closing-action planning** — next closing action in the plan template?. Why: Lucas asked for one fewer closing round-trip, not automatic implementation. → evaluation respects the one-action text rule.
- **🟡 Promotion outside session close** — assess verified promotion without roundup. Why: finished branches wait. → benefit and verification boundary established.
- **🟢 suportar espelhamento de subdiretórios de subskills no sync-skills** — verify prof/slides subfolders mirror. Why: relative subskill links must work across harnesses (24 Sep). → every target resolves the children.
- **🟡 migrar e sintetizar a skill /prof para en-us** — cut and translate core/skills/prof, keeping Portuguese terms where needed. Why: oversized invoked text (24 Sep). → usable at lower reading cost.

### Capabilities and checks

- **🟡 [academic-evidence-tools] Academic evidence intake** — paginated mail search, long attachment names, cached-email PDFs, PROGEPE/federal bulletin discovery; inspect Downloads/progressao-scripts first; keep progression leads (279/2024, 1.022/2025). Shared defect: ISSUES.md [b20261024-mail-search-attachments]; Claude/Codex reports, 24–28 Oct. Why: RDA/progression need reliable intake. → a bounded search retrieves its documents with provenance.
- **🟡 Research intake** — require question/owner and source inventories, denominators, figure checks, early checkpoints, search limits, human-only court lookup. Why: recurrent omissions/loss. → one report preserves the contract.
- **🟡 Report publishing** — source resolution, renumbering, Markdown-to-page, neutral named-link domain. Why: repeated scratch scripts. → Lucas selects a verified capability.
- **🟢 Full-PDF review input** — full PDF extraction before peer-review simulation in flows/research/review.md. Why: abstract/HTML-only review misses tables, equations, appendices (Lucas, 26 Sep). → review reads binary and extracted text.
- **🟡 PDF throughput** — compare description engines on a long document: latency, memory, fidelity, reading order; original vs v2 [unlimited-ocr] (refs/REFS.md [unlimited-ocr], [laws-markdown]). [figura-v2] (Lucas, 25 Nov): px/aspect floors; describe.py call timeout; convert with `none` + resumable "describe pending" pass; 17% of irrelevant figures still pass, mostly scanned pages (area rule) [src: agent 2026-11-25]. Why: backfills take hours. → time, memory, fidelity evidenced.
- **🟢 image twin: .md irmão com OCR + VLM para imagem isolada** — assets/inspect --twin combining OCR, descriptions, .imgif/video captions. Why: standalone images lack navigable text (25 Sep). → a sibling Markdown is consumed by read gates.
- **🟢 [app-security-audit] AI-app security and legal-compliance check flow** — flow: 20 attack vectors (OWASP-validated) plus baseline legal/UX/a11y/SDK compliance, non-normative (`refs/vibe-coding-security-20.yaml`, `refs/app-legal-compliance-checklist.yaml`). Why: repeated ad-hoc checks. → one app audit runs end to end with primary sources.
- **🟡 MatrAIx evaluation** — compare simulated-user testing with our checks. Why: possible behavioral coverage. → bounded validity/limits recorded.
- **🟢 [shoot-unbundle] shoot --unbundle flag** — unpack base64+gzip artifacts in tools/web/shoot. Why: avoid scratchpad scripts (INBOX 2026-10-31). → it unpacks cleanly.
- **🟢 avaliar iris (Rust CLI + MCP) como visão/câmera para agentes** — assess brijr/iris screenshots of local/published pages. Why: agent vision lead (25 Sep). → tools/web/SPECS.md records compatibility and verdict.

### Drive, Google and writes

- **🟢 [drive-write-guard] Protected Drive ids** — a hook refuses gdrive/gdocs writes to listed ids; first, the CAPD folder. Why: one sentence in capd/CONTEXT.md is its only guard (11 Nov). → a write to a listed id is refused, naming why.
- **🟡 [drive-doc-update] Existing document updates** — in-place replace keeping identity/history/access (`../academy/administration/coordenacao-lc/novo-ppc-bcc/ROADMAP-ementas.md [drive-update]`). Why: missing drive_core capability (19 Oct). → authorized update verifies; norms/edit.md binds originals. *Lucas decides* (21 Nov, CAPD Nº 22): (a) rewrite only agent-created files tagged via `appProperties` while head revision matches; (b) `put --replace <id>` with per-act OK.
- **🟡 Write approval: the live proofs left** (2026-11-26) — live tests of slides, forms, `docs push` with diff, each approved by Lucas; `outputs/remote-edit-gate-plan.md` (c) hook refuses chained `--approve`, (d) asks before quoting `~/.config/workspace-*-write`; does the `Bash(*--approve *)` prompt show in auto mode (asked twice, unanswered). Google test leftovers (`[teste] gate drive`, `[teste] gate docs`, sheet cell Z1) go only with Lucas's OK. Why: sheets, drive, docs proven; three services not. → every service has one approved live write on record.
- **🟡 Forms integration** — settings, response export, consent preflight. Why: repeated manual work/authorization. → required state consistently retrieved.
- **🟢 Trash for generated Drive files** — gdocs/gdrive trash via write token. Why: its own test creations need manual cleanup. → CLI-created files can be trashed by the CLI.
- **🟢 gdrive download --out** — explicit destination instead of Downloads (25 Sep).

### Slides, video and teaching

- **🔴 Canva leaf: agent builds and moves a Canva deck, Match & Move included, no human click per deck** — billing/alternatives first; decide shapes/connectors vs SVG with Lucas; verify MCP grant or Apps SDK fallback; via /craft, k10 reproduces k1 clickless, oracle-verified; reread the shared deck each turn. Evidence: tools/slides/SPECS.md, outputs/canva-poder-desenho.md, outputs/.drafts/canva-poder/{oracle.py,mcp_spike.py}. Why: Lucas prefers Canva; seeds keep motion. → verified k10 lets Lucas choose the home.
- **🟡 Proved presentation utilities** — keep proved benchmark utilities if PowerPoint stays; exhaust native features first. Why: useful work is only local. → retain/reject the rest and rule on online measurements.
- **🟢 gslides frames** — element/start/end/frame-count/easing batch generation. Why: duplicateObject plus transforms proved PDF-safe frames (14 Aug); left is ergonomics. → command handles both traps in tools/slides/SPECS.md.
- **🟢 gslides WCAG contrast lint; mutool draw -w for previews** — pdftoppm crops page bounds (25 Sep).
- **🟢 portar utilitários de slides_build.py para core/tools/slides/gslides** — split, copy, notes, images from ai4good/slides_build.py. Why: reuse proved utilities (23 Sep). → subcommands have meaningful checks.
- **🟢 Claude Slides/Design comparison** — against gslides/slides_build. Why: Lucas asked for repo-to-deck assessment (27 Sep). → differences and verdict in tools/slides/SPECS.md.
- **🟢 Staged slide/animation generation** — script→storyboard→visual→render with intermediate Markdown. Why: Van Clief reference (30 Sep). → convention in tools/slides/SPECS.md and a pilot.
- **🟢 Slide visual subskills** — photo search, shape drawing, styled diagrams for /slides. Why: Lucas asked for better visuals (30 Sep). → each validated on a real deck.
- **🟢 Course-template backport** — proven ai4good/disciplina.md refinements to the canonical template. Why: share semester learning (30 Sep). → template keeps cfpages compatibility.
- **🟡 submissão interativa de artefatos por matrícula e validação no site de disciplinas** — link submission by enrolment, teacher acceptance. Why: course-page intake (30 Sep). → prototype works on a published disciplina.md.
- **🟡 compare HotClip, Drift and Clipa** — Portuguese captions, readability, editing, export, cost. Why: classes/Virada production. → tools/video records a verdict before adoption.

### Assessments and leads

- **🟡 [visual-comparisons] Printed values** — retain printed image values; label bar estimates with uncertainty. → fit evidenced.
- **🟡 [owly-transfer] Wireless compatibility** — check wireless adapter/device compatibility for Owly. → checked.
- **🟡 [qwenputer] Foundations** — compare with deterministic tools (merged-model/selected-test limits). → limits evidenced.
- **🟡 [tool-comparison] Tool fit** — [rated-tools] voice/workflow/media tools. [soundbox] local audio clients, resources, model licences. [hex] Portuguese dictation, Linux shortcuts/paste, latency; agent invocation separate. [hob-desktop] local file/tool workflows, hardware, offline limits. → fit evidenced.
- **🟡 [document-access] Source access** — [firecrawl] vs our fetch/search on hard sources: coverage, hosting, failures, cost, Alexandria citation fidelity/freshness. [nomad] offline resources, language/accessibility, RAM/disk before optional AI. → fit evidenced.
- **🟡 [local-inference-options] Local inference** — [colibri-streaming] pin JustVugg/colibri, RAM/disk/tok/s first (high prio). [glm52-comparison] local vs hosted cost/memory. [strata-local] laptop memory/disk/quality. [mesh-llm] trusted nodes/cost. [deepinfer] datacenter only. [airllm] verify Kimi-in-C storage/speed first. [model-continuity] provenance/licence/integrity. [gpu-unlock] workloads/precision/power. [qwen-modified] provenance/hardware/quality vs original. [twil-8b] Q4 on laptop vs bf16 scores. [inkling] verify primary card/benchmarks (`refs/thinking-machines-inkling-looped-local.yaml`). → fit evidenced.
- **🟢 [inbox-1117] Captured workflow tools** — [sag-wiki] 10 lookups vs grep. [cl4r1t4s-watch] weekly diff. [apiv] craft gaps. [expired-findings] find the source. [merge-checks] map to our hooks; trial osv-scanner. [rune] render-to-PNG prototype. [token-context] one craft fix, one class (refs/REFS.md). → each compared with a reject criterion.
- **🟢 [mcptoon-context] Tool and skill discovery** — on-demand schema discovery vs current context cost/reliability; Dobra roadmap. Why: lead. → bounded results precede adoption.
- **🟢 [rea-assessment] Reverse-engineering and media demos** — identify REA/PhotoCraft/EffectCraft; compare methods, media, licences, legal claims. [cadcraft] agent-controlled drawing, clients, formats; construction: ../branches/casinhas/ROADMAP-obra.md; Virada roadmap. Why: repeated discovery/production. → evidenced transfer or rejection.
- **🟢 [visual-tools] Captured visual tools** — Hairline/ff-tracking/Papermorph (editability/a11y/fidelity); [web-motion] browser export; [anatomy] animation/sprites; [motionmaxxing]/[t3-video] teaching fit, licence, render cost; [video-motion-skills] HyperFrames/Remotion/Manim, p5.brush, Scenario 3D OS (refs/REFS.md). Why: teaching/agent visuals. → fit or rejection evidenced.
- **🟢 [expert-depth] Prompt depth** — attributed Felix Rieseberg prompt vs prepare/research: raw sources, methods, independent checks. → useful cuts or rejection.
- **🟢 [modder-patterns] Universal Modder** — discovery, live checks, field notes. Why: repeated discovery. → transfer or rejection evidenced.
- **🟡 Unslop, aihero.dev and Oil UI** — heydamir/unslop, aihero.dev grill-me/implement and Oil UI on one desktop/mobile screen: usability, accessibility, cost. [ux-20] map speech→screen items, retaining gaps; compare guidance and test changes, not universal thresholds. Why: leads. → verdicts or rejection.
- **🟡 Desktop hyperagent — high priority, week** — reuse aiwbot/Dobra (voice, discovery, context, routing, quotas); assess OpenHarness Linux/lineage/trust (refs/REFS.md; ../code/aiwbot/ROADMAP.md [mobile-session-relay]). [unsloth-browser] permissions/network/memory in one browser task. [voice-studio] Portuguese narration, licence, memory, latency, export. [dessa] release/access/licence, Portuguese relevance; primary page unread. Why: fragmented interaction (Lucas, 7 Oct; Claude, 23 Oct). → Lucas chooses a concrete design.

## Blocked — waiting on a trigger

**🟢 Video-family naming** — page fallback makes this link→text, not video-only. Trigger: next related core/tools path change; tools/SPECS.md § Naming rules out an isolated third rename.

## Deferred — flows and agents, findings kept, nothing spent

Flows/agents wait for v1 (Lucas, 25 Aug); observed 24 Aug failures preserved (orchestrator reversion, router experiment gate, 18 KB routing read overhead, uncapped Loop 4b).

## Rejected
- Write approval by pid or plan age (panel, 25 Nov): pid is new each run, 5 s proves no reading; use a prompt-turn stamp (outputs/remote-edit-gate-plan.md).
- Figure OCR vs page text as relevance rule: pymupdf puts the image's OCR in the page, so all score ~1 (25 Nov).
- Global TMPDIR on the workspace disk (27 Nov): NTFS/FUSE reads mode 777, failing owner-only tests; Claude Code's scratchpad refuses a symlink off /tmp. Use per-caller `platform_law.scratch()` + SessionStart sweep.
- Figure weights shipped in tools/pdf: fit on one corpus (25 Nov).
- Canva motion through PPTX: import/export reduce Match & Move to fade; use a copied seed (3 Oct).
- Outside-skill survey: DM-gated unlinked leads duplicated existing guidance; reopen from a real repository (25 Aug).
- Post-read hook consuming handoff: appends between read and delete vanish; only `--take` under lock (10 Nov).
- Per-write ownership check, and blocking roundup after N non-promotions: a write log cannot prove ownership; skips had causes (10 Nov).

<!-- routing:start -->
## Routing

| Part | Description | Items |
|------|-------------|-------|
| [`ROADMAP-orchestration.md`](ROADMAP-orchestration.md) | ← add description | `quota-pacing-and-live-catalog` `orchestration-telemetry` `deterministic-control-plane` `delegate-v1` `orchestrate-by-default` `live-model-catalog` `secretary-hooks` `wos-diet` `subscription-review` `wos-lut` `wos-state` `soaking-fires` `session-reap` |
<!-- routing:end -->

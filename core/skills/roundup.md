---
name: roundup
description: >
  Full session-close ritual (Phases 1–5 + handoff --write + resume command — NOT just the core/tools/wos/roundup git script). Run at session end or when the context meter advises it.
---

# Roundup skill

Three judgment phases, one script, one hand-off. Single-answer work (suite, merge, push) is the Phase 4 script — **never by hand**; this is the session's costliest turn. Write directly; ask only on conflict or destructive ambiguity.

Arguments: $ARGUMENTS (next-session focus, passed to `/handoff`)

**Output rule:** a phase with nothing to say says nothing — no header, no filler, no invented next step. A clean close is three lines.

## Phase 1 — Clear completed work

```bash
find . -maxdepth 3 \( -name "ROADMAP.md" -o -name "ISSUES.md" \) 2>/dev/null | sort
git log --oneline -10
```

- **Done work is deleted; git is the history** ([`SCHEMA.md`](../SCHEMA.md) § No archive types): completed `ROADMAP.md` items (`- [x]`, done, shipped, merged, ✅), resolved `ISSUES.md` items (regression spec `test/**/b<N>-*` is the proof; [`issues-gate.py`](../hooks/checks/issues-gate.py)).
- **Advance, not only delete:** cut the `Done when` clause met. Re-read ROADMAP against `## Agora` (≤3 `[tag]` pointers in root `ROADMAP.md`); confirm/re-rank, cut/demote/defer stale. Near the `orchestrate` budget → cheap read-only gatherer does the diff scan (`<=1.5k` tok). No root ROADMAP/Agora → create, rank with Lucas (`handoff --write` refuses without).
- **Never delete** an approach tried and rejected (git never saw it): one line under `## Rejected` in `ROADMAP.md` (ditched goal: `## Ditched` in `brain/GOALS.md`) with the reason.

## Phase 2 — Route session knowledge

Conflict with existing content → ask first.

- Design decision + rationale → `SPECS.md` Architecture Decisions; convention/rule → `SPECS.md` Conventions.
- Bug not fixed → owning repo `ISSUES.md`; new technical item → owning `ROADMAP.md`; both tagged `[src: agent YYYY-MM-DD]`.
- Reference/link/paper/tool → domain `refs/REFS.md` (see `/inbox`).
- Personal/admin/life/teaching task, or project task with hard deadline → owning goal backlog `brain/goals/*.md`; no owner → hand-off. Goal insight → `brain/goals/[goal].md`.
- Skill improvement → the skill file; workspace-wide rule → `AGENTS.md`; doesn't fit → `ISSUES.md` of the repo worked in, tagged.
- `CONTEXT.md` only for a critical constant/quick-start needed at next session start. Never for routing blocks (hooks sync), behavioral cues (→ `SPECS.md`/`AGENTS.md`), or decisions. Memory only if homeless everywhere.
- **Never `brain/INBOX.md`** — Lucas's capture; agent findings there get promoted as if he said them.

**Boundary question — what belongs in the WOS at all?** One pass over what was touched; write only a real answer:
- **Does not belong here** — a project's, nested repo's, or nobody's; say where it goes.
- **Belongs, wrong shape** — wrong file/type or a word doing two jobs; record the asymmetry even unfixed (`AGENTS.md`).
- **Could be a satellite repo** — big, separate subtree (like `code/*`); cost it by what it BREAKS (hooks naming its path, goal files pointing in, pointer check).

## Phase 3 — Count the INBOX, do not drain it

Run nothing: `INBOX-REMINDER` already printed the count at SessionStart (only above threshold). If it fired and `$ARGUMENTS` names no other focus, hand `/inbox` to Phase 5 as `Next action` with the count. Else say nothing. Draining is the next session's first act.

## Phase 4 — Close

Commit the session's work in every held repo (the script exits 2 on a dirty tree). Then, once:

```bash
core/run tools/wos/roundup
```

[`core/tools/wos/roundup`](../tools/wos/roundup) closes the held repos ([`SPECS.md`](../hooks/git/SPECS.md)): green → merge to `develop` + push; red → push feature only; never moves `main`. It also runs `ask plan --diff --apply-calibration` (0 tok), reaps orphans; `close-report.py` adds the `Orchestration Audit`. `outbox:` line → fold in and clear (`core/run tools/wos/note`) or leave. **Every line it printed is the hand-off's State block** — copy, don't re-derive.

The context score uses peak input tokens, including cached input. It weights the orchestrator grade and the mean worker grade equally and reports incomplete coverage when a peak is missing.

- Refused merge = a decision, not a failure: report it, never work around it.
- Incoherent work (half-applied refactor) → `core/run tools/wos/roundup --draft`. "Milestone unfinished" is not a reason: green, coherent, partial work belongs on `develop`.
- `[DEMOTE]`, `[ROLE-GAP]`, recurring drift → propose a 1-line update to `core/roles/`, `/orchestrate`, or `orchestration-ranking.md`. Intentional waivers: `ask plan --waive` / `ask --waive`.

## Phase 5 — Hand off

Run `/handoff $ARGUMENTS`; it decides whether one is warranted — never pre-empt it or hand-write a block if it declines. Report, omitting empty lines: what was deleted (one line); what was written (one line per file); every Phase 4 line verbatim. No summary, no next steps. Close with the resume prompt ([`handoff.md`](handoff.md) § Output words), or nothing if `/handoff` skipped.

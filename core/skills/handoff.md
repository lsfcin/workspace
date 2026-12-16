---
name: handoff
disable-model-invocation: true
description: Emit a copy-pasteable resume prompt for the next session. For the full session-close ritual use /roundup, which calls this.
---

# Handoff skill

Resume prompt for the next session. Capture only what is **not in project files** — point, don't repeat.

Arguments: $ARGUMENTS (next-session focus)

## Decide first — anything to hand off?

**Work finished, no next action → do not emit a resume prompt**: it *manufactures* a next action before `/clear`. Say *nothing open — no hand-off written.* and stop. Mid-flight work or pending decision → write it; unsure → write it.

A handoff points; the ROADMAP is the plan. Each thread of a taken handoff is finished or moved to `ROADMAP.md` / `ISSUES.md` — never carried forward, never dropped. Dead end → `## Rejected`.

## State

If [`core/tools/wos/roundup`](../tools/wos/roundup) ran, its printed lines *are* the State block — copy verbatim, gather nothing. Otherwise:

```bash
git branch --show-current; git rev-parse --short HEAD; git status --short | wc -l
git for-each-ref --format='%(refname:short) %(upstream:track)' refs/heads
git log --oneline main..develop | wc -l
```

Cite verification only if fresh, else "not run". **Report divergence (`[ahead N]`, `develop` ahead of `main`), never fix it** — promotion is `/roundup` Phase 4.

## Output

- One handoff per repo: `core/run tools/wos/handoff --json` lists `repos`. Block to temp file, then `core/run tools/wos/handoff --write <file> --repo <path>` (→ `outputs/handoff-<key>.md`; never overwrites pending). `--write` enforces: four sections, ≤600 chars outside `State`, real `[tag]`/ids, root `ROADMAP.md` with `## Agora`. Pass `--session`/`--agent` if env is missing.
- Opened only by `core/run tools/wos/handoff --take <key>` (prints, deletes; `handoff-gate` refuses other reads).
- **Never spawn a successor session** ([`SPECS.md`](../SPECS.md) § AD-09).
- Omit empty sections; no placeholders. Name what you **decided alone** (choice + option not taken) so Lucas can object cheaply.

```
## Resume — [PROJECT] — [DATE]

### Next action
[ROADMAP [tag] or ISSUES id + one line of mid-flight state; `none` if closed clean. Approved outward
 actions are done this session; left for later reads "ask Lucas", never "authorized".]

### Worked on
[≤3 bullets, only what no list already holds.]

### Decided without asking
[One line each: choice + option not taken; point at the SPECS.md AD if written. Omit if none.]

### State
[Every line core/tools/wos/roundup printed, verbatim, in order; else "roundup not run".]
[≤2 files worth opening first, only if not obvious from ROADMAP.]
```

## Output words

> Resume prompt ready — written to `<returned path>`. Open a new session and start it with: `Roda <returned resume>, depois entra em plan mode e discute comigo em detalhes (em pt-br) qual vai ser o plano pra essa sessão.` — one line per repository.

Plan, never "continue"; take, then plan (the take deletes a file, which plan mode forbids). Commands for Lucas use absolute paths, never a relative `cd`.

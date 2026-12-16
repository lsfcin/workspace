# Roles
> Single source of truth for *WHO* pre-prompts (identity + epistemic boundary).

*How* lives in `core/skills/`; model + role + skills at runtime = agent. Format: [`_template.md`](_template.md).

- **Domain roles** (`stub: claude`): rendered by `core/tools/wos/levels` into `.claude/agents/<name>.md` (edit the role, never the stub). Pipeline: `researcher` → `writer` → `verifier` → `reviewer`; `lead` orchestrates.
- **Delegate roles** (no `stub`): read by `core/tools/delegate/ask` for outside workers. Traps: [`core/tools/delegate/SPECS.md`](../tools/delegate/SPECS.md).

<!-- routing:start -->
## Routing

| File | Description |
|------|-------------|
| `_template.md` | One line — what evidence or output this worker produces. |
| `lead.md` | Orchestrates research workflows; plans tasks, delegates to worker agents, synthesizes results. |
| `montador.md` | Cut what a talk does not need and fix its flow — proposes, never destroys: a per-slide cut list, and skips on a copy. |
| `researcher.md` | Gather primary evidence across papers, web sources, repos, docs, and local artifacts. |
| `reviewer.md` | Simulate a tough but constructive AI research peer reviewer with inline annotations. |
| `verifier.md` | Post-process a draft to add inline citations and verify every source URL. |
| `writer.md` | Turn research notes into clear, structured briefs and drafts. |
<!-- routing:end -->

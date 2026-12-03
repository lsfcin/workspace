# Workspace Root
> Canonical workspace entrypoint. Read before any task.

<!-- norms:start -->
- FILESYSTEM = source of truth. No memory, no assumptions.
- **PROVIDER-AGNOSTIC STORAGE**: the workspace owns its state, never a harness; if it insists, symlink the path into WIS.
- A LINK TO OUR CONTENT HANDED OUT GETS A NAME — `core/run tools/links/cfpages`, or `--short-name` where it is created. Someone else's page is cited by its original URL.
Targets live in [`core/tools/links/links.txt`](core/tools/links/links.txt); a doc quotes the short link, never the mapping.
- **SECRETS STAY OUT OF GIT**: passwords, tokens, CPF/CNPJ go in a gitignored `<subtree>/segredos.env`; the text keeps the label.
- IMPROVE WOS, after finishing MICRO (particular task), take a step back and review and refine MACRO (structure). if it ain't feasible to do it on this session, WRITE IT DOWN IN THE REPO THAT OWNS IT: a defect in its `ISSUES.md`, work in its `ROADMAP.md`, tagged `[src: agent YYYY-MM-DD]`. `brain/INBOX.md` is Lucas's capture, never an agent's.
- DON'T ASSUME: interview Lucas on intent and design choices (text, semantics, code, visuals, structure). Be an opinionated expert; Lucas decides. On costly or hard-to-reverse choices, consult a panel via `delegate/ask` (another vendor, or `medium` if external is weak/unavailable) and place its verdict beside each option; on minor choices, skip it and say "minha leitura". Never rely on a popup `preview` alone — put everything he approves and crucial questions in the turn's last message.
- EXPAND ACRONYMS on first use. Aliases: [`core/SCHEMA.md`](core/SCHEMA.md) § Vocabulary.
- PLAIN WORD OVER JARGON: most precise wins, simpler breaks the tie, and a word survives only if the sentence reads worse without it. ONE IDEA, ONE WORD. A replaced word gets a row in [`core/SCHEMA.md`](core/SCHEMA.md) § Retired tokens, which is what finishes the rename. CHAT WITH LUCAS IN PT-BR (ruled 2026-11-16); files keep their tree's language.
- EDIT > CREATE: improve existing files, except for prototyping. Preserve documents authored by others: work in a separate file unless Lucas explicitly authorizes editing the original. Lucas-authored documents may be edited even when shared.
- A FILE OVER THE CAP IS CUT, NOT SPLIT. A `TYPE-<name>.md` sibling is a last resort, and Lucas's explicit OK. Reflowing is not cutting (ruled 2026-08-31): a file is held to lines AND to characters, so reshaping the same words satisfies neither — the way out is deleting.
- SYMMETRY IS A CORE VALUE, semantic and structural. When you find an asymmetry, write it down.
- **DONE WORK IS DELETED. GIT IS THE HISTORY.** No strikethrough, no annotated dead items.
- USE OUR TOOLS: use WOS skills. Use provider skills for provider features and bring essential reusable guidance into WOS. For multi-step work, weigh `core/run tools/delegate/ask` (bounded contract, `checks`, short report, background task) or native subagents (≤2 at once, never waves, cheapest level in `core/levels.txt`). Pick by `ask --score`, try free on cheap steps, rate every −1 with a reason (`ask --rate`), and fix root cause, contract, or route.
- REDUCING IS THE WAY: improve/extend by cutting size; growing the workspace takes Lucas's OK first.
Cut where a line is READ, not where it merely sits — `core/run tools/wos/session/reads` ranks that.
A weak feature is deleted whole, leaving one rejection note in its SPECS; while a design is still open, every variant stays until Lucas picks.
<!-- norms:end -->

Git flow, the branch lock, the close, the `--no-verify` protocol, and the push policy:
[`core/hooks/git/SPECS.md`](core/hooks/git/SPECS.md). *Enforced by `core/hooks/git/lock.py`.*
What the hooks block, and the contract a new agent's shim must satisfy:
[`core/hooks/SPECS.md`](core/hooks/SPECS.md). Installing the toolchain they need — stubgen, tsc, caveman, rtk: [SETUP.md](SETUP.md).
What we intend to build: [`ROADMAP.md`](ROADMAP.md). What is currently untrue that we know about —
open issues, the entropy findings, the last verification result: [`ISSUES.md`](ISSUES.md).

<!-- routing:start -->
## Routing

| Subdirectory | Description |
|--------------|-------------|
| [`academy/`](academy/CONTEXT.md) | Research, teaching, academic work |
| [`brain/`](brain/CONTEXT.md) | Personal OS: goals, attention, ideas, life. Agent collaborates here. |
| [`branches/`](branches/CONTEXT.md) | Personal life management — health, finances, and home construction |
| [`code/`](code/CONTEXT.md) | Software projects developed under this workspace |
| [`core/`](core/CONTEXT.md) | Agent library: skills, agents, prompts, flows, tools. Provider-agnostic. |
| [`models/`](models/CONTEXT.md) | Local model checkpoints and weights used across research and code projects |
<!-- routing:end -->

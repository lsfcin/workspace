# Code
> Software projects developed under this workspace
> spec: none

Read target files, grep callers, and read module facades (`index.ts` / `__init__.py`) before editing. Enforced by review: single responsibility per file, reuse over copy-paste, guessable names, refactor after each coding prompt. Hard-to-picture UI choices: ship options behind one switch ("peca por excesso").

- **Style (R1–R6), specs, structure:** `SPECS.md` · `SPECS-style.md` · `SPECS-structure.md`
- **Git flow/lock:** `core/hooks/git/SPECS.md` · **Limits:** `core/hooks/limits.env` · **Verify rationale:** `ROADMAP-verify.md`
- **New project/CONTEXT.md:** `_templates/` (line 2 `> description`, line 3 `> spec:`; routing block auto-synced).

<!-- routing:start -->
## Routing

| Subdirectory | Description |
|--------------|-------------|
| `_templates/` | Project templates — CONTEXT.md, README.md, SPECS.md, ROADMAP.md skeletons |
| `aiwbot/` | Provider-agnostic bot: control swappable coding agents (claude·opencode·copilot) from chat. |
| `apptime/` | Android app to reduce phone addiction through awareness, without blocking |
| `corpora/` | Real-time 3D computer vision pipeline — depth, pose, segmentation from webcam |
| `cria/` | Workflow executável de ideação híbrida (motores de criatividade + score de fronteira semântica + kill-tests). Twin de pesquisa: `academy/papers/2027-CHI-cria/`. |
| `dobra/` | Context folding + small local models: task-tree runner where SLMs do leaf work under folded context. Paper twin: `academy/papers/2027-ICLR-dobra`. |
| `docs-ufrpe/` | Documentos oficiais da UFRPE em Markdown, um setor por vez, cada um com a fonte oficial e a data de captura. |
| `flows/` | Graph-based workflow engine — typed slots, YAML-defined flows, pluggable agents |
| `freeai/` | Mapa das opções gratuitas para codar com IA — harnesses de CLI e IDE, provedores com camada gratuita e modelos open-weights, em tabelas comparativas com limites reais e links oficiais. |
| `gira/` | Protocolo + plataforma de crédito mútuo local com matching por agentes de IA — motor do núcleo circuito do instituto (Sardex×Mumbuca com clearing multi-hop). Primeira vertical: feira agroecológica (da-feirinha). |
| `isoroll/` | Fast browser tabletop: real-time 3D that reads as 2D NPR (ink, hard light bands), 8+1 views, D&D grid play on phone and PC. |
| `isoroll-content/` | Offline asset generation pipeline for the isoroll Foundry VTT module |
| `isoroll-module/` | Foundry VTT v14 isometric projection module — TypeScript + Vite + SCSS. |
| `laplata/` | Mapa vivo dos fluxos de dinheiro no Brasil — pipeline de dados abertos (BCB, IBGE) + visualizações que revelam ralos. Infraestrutura do programa instituto (núcleo 4) e estágio 1 do motor de ideação. |
| `montagrade/` | Interactive browser tool for drafting a UFRPE course curriculum grid; LC is the default grid |
| `obra/` | Somar o dinheiro da obra e primar o STT com o vocabulário dela. Dados em `branches/casinhas/`. |
| `rastro-da-banca/` | Exemplo excelente dos artefatos tec, flx e exp da disciplina AI4Good: o exemplo oficial do faster-whisper, com entrada e saída trocadas para pedidos de feira, o fluxograma do pedido e os pilotos dos dois experimentos. |
| `spacemantics/` | Verifiable spatial DSL (texpace) + deterministic checker that lift LLM spatial capability across 2D/2.5D/3D/4D |
| `voti/` | Political alignment tool comparing user answers to real deputy voting records — ARCHIVED as a spec |
| `wos/` | — |

| File | API | Description |
|------|-----|-------------|
| `ROADMAP-spec-drive.md` | — | Enforcement rollout making the spec the contract for `code/` modules: verifiable inputs/outputs/invariants that precede and govern the code. Goal: [spec-driven-development](../brain/goals/spec-driven-development.md). |
| `ROADMAP-verify.md` | — | Testing-discipline rollout for `code/` projects: make agents verify their own results (no human eye per prompt) and enforce code centralization. Pilot: isoroll-module. Second: apptime. |
| `SETUP.md` | — | Per-language setup, facade templates, and project template reference |
| `SPECS-structure.md` | — | How a project is laid out: its files, its module specs, and its facade. |
| `SPECS-style.md` | — | How a file is written, how big it may get, and when a directory splits. |
| `SPECS.md` | — | Engineering conventions, architecture decisions, and process rules for all code/ projects. |
| `eslint.shared.js` | `localPlugin`, `sharedRules`, `countCallsInSubtree`, `getChainDepth` | Shared ESLint rules for all TypeScript/JavaScript projects under code/ — R1-R6 style enforcement. |
<!-- routing:end -->

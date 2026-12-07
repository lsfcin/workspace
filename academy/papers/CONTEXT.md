# Papers
> LaTeX papers, submissions, manuscript workflows

Each paper is its own subdirectory with its own git repo (Overleaf as remote). Local compilation is
primary; Overleaf is the sync/checkpoint for final validation.

Every rule that constrains a paper — naming, file size, first-line comments, on-demand LOD interfaces,
the `refs/` schema and tag vocabulary, writing quality, evidence discipline, git — plus how to
create a new paper and how to build one: [SPECS.md](SPECS.md).

## Research

`/research lit "topic"` · `/research review sections/03_related_work.tex` · plus the CLI tools in
[core/tools/CONTEXT.md](../../core/tools/CONTEXT.md) (`papers`, `search`, `fetch`). Workflow
protocols: [core/flows/](../../core/flows/CONTEXT.md).

<!-- routing:start -->
## Routing

| Subdirectory | Description |
|--------------|-------------|
| [`2026-JBCS-relativistic_raytracer/`](2026-JBCS-relativistic_raytracer/CONTEXT.md) | JBCS special issue paper on relativistic raytracing benchmarking for SVR 2026 |
| [`2026-SIBGRAPI-relativistic_raytracer/`](2026-SIBGRAPI-relativistic_raytracer/CONTEXT.md) | SIBGRAPI 2026 paper on relativistic raytracing benchmarking |
| [`2027-CHI-avdspace/`](2027-CHI-avdspace/CONTEXT.md) | CHI paper workspace for a structured design-space synthesis of autonomous-vehicle communication in mixed traffic. |
| [`2027-CHI-cria/`](2027-CHI-cria/CONTEXT.md) | Hybrid human-AI ideation as mechanism design — classroom study. Targets: LBW CHI 2027 (piloto), full CHI 2028. |
| [`2027-ICLR-dobra/`](2027-ICLR-dobra/CONTEXT.md) | Context folding + SLMs on consumer hardware — research twin of `code/dobra`. Target: ICLR 2027 (~Sep 2026 deadline). |
| [`ai4good/`](ai4good/CONTEXT.md) | Visão + sistema + piloto: o papel moral da IA — da captura de atenção e da guerra à reconfiguração das lógicas sociais. Sessão Opus dedicada pendente. |
| [`back2dsl/`](back2dsl/CONTEXT.md) | Research program: a verifiable DSL is the only interface that makes an agent's output checkable — between agent and tool, and between agent and human |
| [`mechanism-search/`](mechanism-search/CONTEXT.md) | Paper embrião: busca de mecanismos sociais com LLMs ancorada em dados de fluxo financeiro — método do motor de ideação do instituto (`branches/instituto/MOTOR.md`). Alvo: EAAMO / CSCW / Collective Intelligence (pré-venue, sem LaTeX). |
| [`mutual-credit-ai/`](mutual-credit-ai/CONTEXT.md) | Paper embrião: agentes de IA resolvendo iliquidez em moedas complementares (clearing multi-hop e matching contínuo). Twin do núcleo circuito (`branches/instituto/nucleo-circuito.md`) e de `code/gira`. Alvo: EAAMO (pré-venue, sem LaTeX). |
| [`pls-pix/`](pls-pix/CONTEXT.md) | Paper embrião: prize-linked savings via Pix contra o dreno das bets no Brasil (desenho de mecanismo + piloto). Twin do núcleo virada (`branches/instituto/nucleo-virada.md`). Alvo: EAAMO / dev econ (pré-venue, sem LaTeX). |
| [`spacemantics/`](spacemantics/CONTEXT.md) | Benchmark+method paper: a verifiable spatial DSL lifts LLM spatial capability across 2D/2.5D/3D/4D and across models |
| [`wos-ablation/`](wos-ablation/CONTEXT.md) | Paper embrião: does an enforced agent workspace actually make an AI coding agent better? Ablation over this repo's gates, skills, and hooks. Alvo: AIware / ICSE-SEIP / FSE-Industry (pré-venue, sem LaTeX). |

| File | Description |
|------|-------------|
| `ROADMAP.md` | Papers Roadmap |
| `SPECS.md` | Rules for every paper under `academy/papers/`: naming, size, comments, on-demand LOD interfaces, `refs/`, writing, and git. Extracted from `CONTEXT.md` so opening a `.tex` does not charge the chain. |
<!-- routing:end -->

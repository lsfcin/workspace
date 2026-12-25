# Workspace roadmap

> Everything still open in the workspace repo, in one file. A finished item is deleted; a killed one gets **one line** under § Rejected so it cannot come back looking new.
>
> **Three fields per item, no fourth.** *What* will exist · *Why* it is worth building · *Done when*, the observable that ends it. **HOW is the job of the session that takes the item.** Rules live in their `SPECS.md`; numbers live in `core/experiments/` and `ISSUES.md`. Re-run an instrument.
>
> 🔴 Lucas decides · 🟡 an agent can rule alone · 🟢 mechanical. Items are named, never numbered.
>
> **`## Agora` is what comes now: ≤3 `- [tag] — why now` pointers to items in any ROADMAP of this repo. The item stays in its section.** Lucas ranks it. `handoff --take`, `wos/take`, `/roundup` and SessionStart show it, and `handoff --write` refuses an Agora or a Next action that points at nothing (Lucas, 2026-11-26).

## Agora

- [deterministic-control-plane] — S1–S3, R1b, Branch 1 (`heredoc-gate`), Branch 2a-1 (espaço `plan_ops`→`contract_check`, roteador unificado + `stats` + `work` herdado, `SESSION_ENV` + AGY verificado nos 3 harnesses, `reroute`/`record`/`manual:<vendor>` honestos, `soaking.live`) e Branch 2a-2 `P0` + `D1` (`turn_approval.py` + `write_approval.py` + `turn.py`) + `D2` (`spend_gate.py`, `1 CODE = 1 chamada`, verificado nos 3 harnesses) + `D3` (`pin` extremo honesto, `--reroute`/`--record` condicionais, `plan-gate.py:130` com `depends_on`, telemetria `plan_waives.tsv`, verificado nos 3 harnesses) entregues. Próximo: Branch 2a-2 `D4` (prova viva real, docs `SPECS.md`/`orchestrate.md` + mirrors, limpeza `outputs/scratch-2a2*` + `outputs/fatia2a*`, poda `ISSUES.md:11` + outbox) → `ISSUES.md:26` → Fatia 2b (paralelismo completo + `GIT_INDEX_FILE` + `locked_plan`) → Fase D (`core/ROADMAP-orchestration.md`, `outputs/scratch-2a2-d3/plan-d3d4-draft.md`)
- [wos-diet] — depois do control plane: `[session-carry]` → `[delegate-v1]` → `layagrep`/`kev` (`core/ROADMAP-orchestration.md`)

## Measurement — does any of this earn its keep

**🟡 the ablation — the repo has never been measured against its own absence**
*What* — variants of the public repo (`lsfcin/wos`, synced by `core/run tools/wos/publish/repo`), one feature off in each, against one synthetic task suite.
*Why* — the workspace compensates for model failures; a rule that outlives its failure is pure cost. It runs before the cutting campaign (Lucas, 2026-09-15).
*Done when* — a **per-feature** verdict is readable. Runs outside this workspace (`academy/papers/wos-ablation/`).

**🟡 [session-carry] what a session carries between turns and sessions — mechanisms to measure**
*What* — benchmark against our baseline (`CONTEXT.md` chain, interface-first read, handoff): `briefd` (git-backed MCP corpus bundle), a cheap decide-only model, GlitchCatClub *state file*, and NVIDIA's ~28k-token aggressive auto-compaction (lead https://www.instagram.com/reel/DgZjXUwx4Iq/?avpt=NTc4MTIwNjQ2YQ== — Lucas, 2026-12-03). Protocol: (1) measure each harness's fixed prompt/tool floor first (28k vs floor+28k vs default); (2) count `precompact-wipe.py` re-reads; (3) paired A/B on 3 multi-step tasks: blind quality, fact/invariant loss, cache/total cost, state file vs native summary; (4) check which harnesses expose an auto-compact threshold. Refs: `core/refs/REFS.md`.
*Why* — they attack the bill in `core/experiments/context-window.md` and `read-amplification.md`; late compaction rots context, early compaction thrashes against fixed overhead. INBOX 2026-09-18, 09-21, 09-27, 09-29, 12-03.
*Done when* — each has a measured verdict, and each loser is deleted from `REFS.md` with its reason.

**🟡 [context-inject-ablation] experimento limpo de injeção head-only de `CONTEXT.md` (Sessão 2, protocolo congelado em `exp-2026-12-08/`)**
*What* — Sessão 1 fechada em 2026-12-08 (preflight 12/12). Executar `academy/papers/wos-ablation/exp-2026-12-08/`, 1 run por vez: `sh run_wave.sh gpt-smoke` → `gpt-core` (`gpt-6.2-sol`/`gpt-6.1-terra`/`gpt-6-luna`, `T2 T3 T4`) → `cross-claude` `sonnet`/`haiku` → `cross-gemini` `hydrogen-medium`/`carbon-low`; julgar cego com `blind_judge.py` (`neon` para Codex/Claude, `codex` para Gemini); aplicar a regra congelada em `exp-2026-12-08/SPECS.md`.
*Why* — provar se micro-`CONTEXT.md` head-only (`nearest` 563 B vs `full` 2.204 B) vencem `none` em qualidade por token; artigo como subproduto opcional (Lucas, 2026-12-08).
*Done when* — matriz julgada sem contaminação, veredito em `core/experiments/subagent-context-chain.md`, `core/profile.txt` atualizado pela regra.

**🟡 avaliar `layagrep` (Laya local + calibração RLCD), `kev` e `jevgrep` para seleção cirúrgica de arquivos**
*What* — executar PoC local de `gak4u/layagrep` / Laya System-1 e da alternativa [`jaredpalmer/kev`](https://github.com/jaredpalmer/kev) (com `dzhng/jevgrep` só como referência; zero-shot apenas como baseline) focada em pesquisar e aplicar calibração RLCD decente sobre código do WOS, medindo RAM/VRAM (vs Whisper local), latência e economia real de tokens contra `CONTEXT.md` + `rg` + LOD (após `[context-inject-ablation]`, `[session-carry]` e `[delegate-v1]`).
*Why* — Lucas (INBOX 2026-09-30; 2026-12-04): busca semântica local pode cortar exploração, mas só deve gerar valor após calibração adequada em cima do repo.
*Done when* — veredito medido (zero-shot vs calibrado vs baseline) em 5 buscas reais e 3 refatorações no WOS.

**🟡 [stt-desktop-ux] ditado por voz local — próximas extensões**
*What* — `dictation` ([`SETUP-dictation.md`](SETUP-dictation.md)) só roda em GNOME + systemd + PipeWire + IBus. Falta: gatilho `"bot ..."`, polimento opcional via Ollama em segundo atalho (`3C`, adiado 2026-12-03: modelo 4B pode obedecer prompts e disputa 6 GB de VRAM com o Whisper) e backends Windows/macOS. A separação por plataforma só nasce com o segundo backend, testado em Windows real (Lucas + argon, 11-30).
*Why* — útil em qualquer máquina do workspace; hoje só Linux.
*Done when* — `dictate install` passa o Verify numa máquina Windows, ou o gatilho / `3C` é entregue.

## Legibility — can Lucas still read what he owns

**🔴 personal design data**
*What* — Decide whether Lucas's palette and fonts cross into the public clone. *Why* — The boundary is unresolved. *Done when* — Publication matches his choice.

**🔴 source-heavy documents**
*What* — Decide how source URLs participate in document limits. *Why* — Source requirements forced an approved dossier partition. *Done when* — Traceable evidence survives without routine sibling files.

**🟡 visualizador de fluxo de commits e trocas de contexto (swaps) entre projetos**
*What* — visualização gráfica do fluxo de trabalho onde cada repositório é uma linha vertical e cada commit é um nó, mapeando visualmente os *swaps* (trocas de projeto) ao longo do tempo para o `/compass`.
*Why* — diagnosticar se a troca de projeto acontece num ponto de parada com marco de valor entregue ou no meio de uma tarefa inacabada, revelando dispersão de atenção e o que está prestes a ser fechado (Lucas, INBOX 2026-09-29).
*Done when* — gerador executável via `core/tools/wos/session` que desenha o grafo temporal de commits e swaps entre repositórios a partir do histórico git.

**🔴 the health picture is built and does not land — redesign it**
*What* — redraw `ARCHITECTURE.html` as a list ordered by colour and symbol, not a mostly empty table. Next deliverable: the Claude Design prompt, resolving one conflict — Lucas wants per-file reads per session there, the one number that breaks determinism (regenerated at every close, it must change only when the workspace does).
*Why* — three drawings answered *what is there*; Lucas ruled this one an inventory with better manners (2026-09-15).
*Done when* — he reads it at a glance and the failing shapes are deleted.

## Portability — would this work on a machine that is not Lucas's

**🟡 the port grew the workspace and the payment is still short** — *after the ablation, not before*
*What* — the cut that funds the port, from the top of `core/run tools/wos/size --weighted` down (the instrument names **this file**, so draining the roadmap and paying the debt are one job). Next candidates: `core/hooks/SPECS.md`, added `feature_law.py` commentary, tools concentrated in `core/tools/wos/` (INBOX 26 Sep / 5 Oct). `publish/repo --orphans` lists tracked files no feature claims.
*Why* — `core/norms/reduce.md`: a session leaves fewer lines than it found.
*Done when* — the **weighted** total (lines served per session) falls; never by cutting `core/experiments/`, the WOS paper's data (Lucas, 2026-09-15). Re-run the instrument instead of quoting a figure. [machine-consistency] Inventory loose files, Downloads and repo inconsistencies before proposing verified cleanup (Lucas, INBOX 30 Oct).

**🔴 the install is a document a person executes, and it should be an interview**
*What* — `SETUP.md` as a deterministic decision tree: fixed questions map what this person wants, then emit a plan their harness executes over as many sessions as needed (Lucas, INBOX 2026-09-18).
*Why* — today the reader routes prose alone (which harness, which features, what is installed); `/install` checks and executes but does not ask. Same answers must give the same plan.
*Done when* — a newcomer answers, gets a plan naming every step, and `/install` runs it.

**🟡 the platform boundary's last answer needs one session run from inside Windows**
*What* — manager names for the 3 `apt` rows (`poppler-utils`, `tesseract-ocr`, `ddgr`); a row claims `system` only once the name is verified on the other managers.
*Why* — an unchecked portability claim is a false green.
*Done when* — each of the three is `system` with a verified name, or stays `apt` with the reason.
How: the machine is dual boot (`/mnt/windows`); from WSL2 the hooks run unchanged (`sh core/run`) and `winget.exe` is reachable: clone, `/install`, read names from `winget.exe search` / `choco search`, feed findings into `SETUP.md`. A native port without WSL is a separate item, blocked on the `sh` in each shim.

**🟡 [health-repo] Migrate `branches/health` into private `lsfcin/health` repo** (2026-12-12)
*What* — Migrate `branches/health` from tracked Workspace files into the existing private `lsfcin/health` repository (which already holds the exercise Markdown, standalone HTML and existing refs), preserving current local references, removing old paths from the Workspace index, and ignoring the nested checkout.
*Why* — Keeps personal health data isolated in its own private repo without cluttering the Workspace index.
*Done when* — `branches/health` is gitignored in Workspace, tracked only in `lsfcin/health`, and local references resolve.

## Workers — who else can do the work

One delegation policy for outside workers and harness subagents: [core/ROADMAP-orchestration.md](core/ROADMAP-orchestration.md).

## Deferred — real work, deliberately not now

- **`academy/` as a satellite repo** (Lucas, 2026-09-18) — **reopen when the ablation has a per-feature verdict**. Buys an independent commit lane (two sessions share one index today); costs 20 hook/tool files naming `academy/`, 10 of 38 goal files pointing in, and `brain/goals/teaching-materials.md` built from those pointers. Lines on disk (18%) is the rejected number.
- **`core/flows/` and `core/agents/`** (Lucas, 2026-08-25) — wait until v1 repo is tight.
- **Anything a nested repo owns** — each keeps its own `ISSUES.md` and fixes its own findings.
- **`[gdrive-integration]`, `[offline-resilience]`, serious OCR** — content/infrastructure, not repo.
- **One `WOS_SESSION_ID` for every harness** (panel recommended, Lucas deferred, 2026-11-10) — **reopen when a drift warning goes missing** on Copilot, opencode or Antigravity; without it, a commit there loses only that warning.

## Rejected

Older killed items live in git: `git log -S'## Rejected' -- ROADMAP.md`.

- **Ditado sempre no clipboard, ou só sem foco** (30-11-2026, Lucas + argon): apaga o copiado; foco IBus mente em Electron/XWayland. Ficou `dictate repeat` (`Alt+Shift+V`).
- **Naive Bayes nos .md para STT; Whisper streaming ao vivo (1B)** (03-12, Lucas + sonnet-agy): NB aprendeu viés de registro e errou `seção 3` (regras 3A-1 em `vocab.json`: 14/14); streaming piora alucinação/pontuação, disputa foco e VRAM.
- **Corte de silêncio por RMS; `hotwords` + `initial_prompt` no `large-v3-turbo`** (03-12): RMS cortou finais válidos (10/10) onde o Silero VAD já basta; hotwords derrubam `avg_logprob` e induzem loops.
- **LoopForge e heartbeat de worker** (21-11, painel unânime): LoopForge é Docker + MySQL ao lado de um craft que já repassa arquivos (só ideias); heartbeat prova vida, não progresso — o timeout mata o grupo. Canário: `echo 'Reply OK.' | core/run tools/delegate/ask --only <worker> -`.
- **TextFold por LLM e `jevgrep` SaaS para `.md` vivos** (04-12): LOD determinístico L0/L1/L2 (`md_lod.py`, 0 LLM, 0 drift); `layagrep` segue em avaliação.
- **Wrappers "chewers" de Bash e truncamento cego em `tool.execute.after`** (03-12, sol + sonnet-agy): 98% dos `head` já são `| head`; wrapper sem tabela não é descoberto; truncar sem arquivo recuperável induz reexecução.
- **Stubs de leitura em disco (`interface-stubs`) e nível `.summary.py`** (07-12, Lucas): LOD de 2 níveis sob demanda em `wos-lod/` (<1 ms, −58% a −99,999% bytes, sem drift).
- **8 normas sempre carregadas em `AGENTS.md`** (07-12): `cap`/`storage`/parte de `improve` têm gate; `links` foi para `academy/CONTEXT.md`, `edit`+`deletion` para `reduce.md`; `acronyms`/`symmetry` diluíam atenção (14→6 normas).
- **Modo `full` legado do `context-inject`** (07-12): o híbrido (head dos ancestrais + completo no `nearest`) evita tabelas de pastas-irmãs.
- **Braço `none` com `CONTEXT.md` no disco e D3 sem fechar `Bash`** (08-12, forense `exp-2026-12-07`): workers leram por `cat` ou furaram via `Bash`, invalidando o contraste.
- **Tabelas `routing:` automáticas em D3 e numeração `01_`/`02_` do ICM** (08-12, Lucas): 78,7% dos bytes eram tabelas; D3 entrega só o head; repo híbrido não é pipeline linear.

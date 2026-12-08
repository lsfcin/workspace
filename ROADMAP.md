# Workspace roadmap

> Everything still open in the workspace repo, in one file. A finished item is deleted; a killed one gets **one line** under § Rejected so it cannot come back looking new.
>
> **Three fields per item, no fourth.** *What* will exist · *Why* it is worth building · *Done when*, the observable that ends it. **HOW is the job of the session that takes the item** — a roadmap carrying its own implementation goes stale the day the code disagrees with it. Rules live in the `SPECS.md` that owns them; numbers live in `core/experiments/` and `ISSUES.md`. Re-run an instrument.
>
> 🔴 Lucas decides · 🟡 an agent can rule alone · 🟢 mechanical. Items are named, never numbered.
>
> **`## Agora` is what comes now: ≤3 `- [tag] — why now` pointers to items in any ROADMAP of this repo. The item stays in its section.** Lucas ranks it. `handoff --take`, `wos/take`, `/roundup` and SessionStart show it, and `handoff --write` refuses an Agora or a Next action that points at nothing (Lucas, 2026-11-26).

## Agora

- [context-icm-sweep] — próxima sessão: aplicar higiene micro-ICM nos 44 `CONTEXT.md` restantes (>350 B / >5L) do `workspace` (+ satélites ativos em lotes), usando 1 worker barato por vez (`deepseek` free / `hydrogen` / `luna` ou `sol` low effort — cota Codex baixa) e apertar `limits.env` + `publish`
- [context-inject-ablation] — após `[context-icm-sweep]` (e folga de cota Codex): rodar experimento limpo congelado em `academy/papers/wos-ablation/exp-2026-12-08/` (`gpt-smoke` → `gpt-core`, 1 run por vez, `gpt-6.2-sol` e inferiores), juiz cego (`blind_judge.py`) e veredito em `core/experiments/subagent-context-chain.md` + `core/profile.txt`
- [wos-diet] — `layagrep` + RLCD PoC (após `[context-inject-ablation]` fechar o baseline; `[session-carry]` segue na sequência)

## Measurement — does any of this earn its keep

**🟡 the ablation — the repo has never been measured against its own absence**
*What* — variants of the public repo, one feature off in each, against one synthetic task suite.
*Why* — this workspace compensates for model failures; a rule that outlives its failure is pure cost.
It also **runs before the cutting campaign** (Lucas, 2026-09-15), because it is what says which mechanism earns its keep. Unblocked 2026-09-16: the repo it varies is `lsfcin/wos`, public, synced one way by `core/run tools/wos/publish/repo` and green on its own suite.
*Done when* — a **per-feature** verdict is readable. Runs outside this workspace (`academy/papers/wos-ablation/`).

**🟡 [session-carry] what a session carries between turns and sessions — mechanisms to measure**
*What* — benchmark against our baseline (`CONTEXT.md` chain, interface-first read, handoff): `briefd` (git-backed MCP corpus bundle), cheap decide-only model, GlitchCatClub *state file* (compact live state vs native compaction/handoff), and **NVIDIA's ~28k-token aggressive auto-compaction** (reported equal/better quality + steep cost cut; lead https://www.instagram.com/reel/DgZjXUwx4Iq/?avpt=NTc4MTIwNjQ2YQ== — Lucas, 2026-12-03). Responsible WOS test protocol: (1) measure each harness's fixed prompt/tool overhead floor first (test fixed 28k vs floor+28k vs default); (2) account for `precompact-wipe.py` re-reads (now cheaper under `gate-nearest`); (3) paired A/B on 3 multi-step tasks measuring blind quality, fact/invariant loss, cache/total cost, and state-file vs native summaries; (4) check which harnesses expose an auto-compact threshold knob. Refs: `core/refs/REFS.md`.
*Why* — they attack the bill `core/experiments/context-window.md` and `read-amplification.md` measure; late native compaction rots context while premature compaction risks thrashing against fixed prompt overhead. INBOX 2026-09-18, 09-21, 09-27, 09-29, 2026-12-03.
*Done when* — each has a measured verdict (including NVIDIA ~28k vs floor+28k vs baseline on blind quality, fact loss and cost), and each loser is deleted from `REFS.md` with its reason.

**🟡 [context-icm-sweep] varredura micro-ICM em todos os `CONTEXT.md` restantes (workspace + satélites)**
*What* — estender a disciplina micro-ICM de `core/SCHEMA.md` (1–3 linhas densas de invariantes/armadilhas/testes, zero duplicação pai↔filho, detalhes longos em `SPECS.md`) aos **44 `CONTEXT.md`** restantes (>350 B ou >5L) do repo `workspace` (incl. `core/hooks/brain/_templates/CONTEXT.md` e `code/_templates/CONTEXT.md` para baixar `CONTEXT_HEAD_WARN`/`CONTEXT_HEAD_BLOCK` em `limits.env` abaixo de 268/281) e, na sequência, aos satélites ativos com maior peso (`code/isoroll-module` 19, `code/flows` 17, `academy/administration` 8, `code/docs-ufrpe` 8, `code/spacemantics` 6, `brain` 2, etc.; 117 heavy ao todo em 38 satélites — `code/wos` sincroniza via `publish`). **Política de custo (Lucas, 2026-12-08):** cota Codex baixa → rodar **1 lote por vez** priorizando workers baratos/grátis (`deepseek` free, `hydrogen`, `luna`, ou `sol` low effort), mantendo contexto do orquestrador <150k.
*Why* — a Sessão 1 provou corte de −48,3% nos 23 heads principais + 100% de remoção de `routing:` do D3; varrer o restante fecha a dívida no corpus inteiro e garante tetos mais baixos antes da ablação final.
*Done when* — todos os `CONTEXT.md` do `workspace` enxugados com `limits.env` apertado, `verify.py` + `publish` verdes, e satélites ativos varridos (ou lote restante roteado em `ROADMAP.md` se dividido em 2 sessões).

**🟡 [context-inject-ablation] experimento limpo de injeção head-only de `CONTEXT.md` (Sessão 2, protocolo congelado em `exp-2026-12-08/`)**
*What* — Sessão 1 fechada em 2026-12-08 (D3 head-only micro-ICM, 23 `CONTEXT.md` enxugados −48,3% nos heads, bypass `Bash` fechado em `post shell` + Codex + AGY, `WOS_CTX_LOG` imune a `pytest` + filtrado por `session_id`, e braço `none` sem `CONTEXT.md` no disco; `probe_gate.sh` 12/12 verde). Executar `academy/papers/wos-ablation/exp-2026-12-08/` (1 run por vez: `sh run_wave.sh gpt-smoke` → `gpt-core` em `gpt-6.2-sol`/`gpt-6.1-terra`/`gpt-6-luna` sobre `T2 T3 T4`, depois `cross-claude` `sonnet`/`haiku` e `cross-gemini` `hydrogen-medium`/`carbon-low`), julgar cegamente via `blind_judge.py` (`neon` para Codex/Claude, `codex` para Gemini) e aplicar a regra congelada em `exp-2026-12-08/SPECS.md`.
*Why* — provar empiricamente se os micro-`CONTEXT.md` head-only (`nearest` 563 B vs `full` 2.204 B) vencem `none` (0 arquivos no disco) em qualidade por token, com artigo publicável como subproduto opcional (Lucas, 2026-12-08).
*Done when* — matriz medida e julgada sem contaminação, veredito registrado em `core/experiments/subagent-context-chain.md` e `core/profile.txt` atualizado conforme regra congelada.

**🟡 avaliar `layagrep` (Laya local + calibração RLCD) e `jevgrep` para seleção cirúrgica de arquivos**
*What* — executar PoC local de `gak4u/layagrep` / Laya System-1 (com `dzhng/jevgrep` só como referência; zero-shot apenas como baseline) focada em pesquisar e aplicar calibração RLCD decente sobre código do WOS, medindo RAM/VRAM (vs Whisper local), latência e economia real de tokens contra `CONTEXT.md` + `rg` + LOD (Sessão 3, logo após higienização de `CONTEXT.md`).
*Why* — Lucas (INBOX 2026-09-30; 2026-12-04): busca semântica local pode cortar exploração, mas só deve gerar valor após calibração adequada em cima do repo.
*Done when* — veredito medido (zero-shot vs calibrado vs baseline) em 5 buscas reais e 3 refatorações no WOS.

**🟡 [stt-desktop-ux] ditado por voz local — próximas extensões (gatilho `"bot ..."`, polimento 3C e Windows)**
*What* — a feature `dictation` ([`SETUP-dictation.md`](SETUP-dictation.md)) só roda em GNOME + systemd + PipeWire + IBus; `dictate install` recusa nos outros sistemas. Falta: gatilho por palavra-chave (`"bot ..."`), polimento opcional via Ollama em segundo atalho (`3C`, adiado em 2026-12-03: risco de um modelo 4B obedecer prompts de agente e disputa pelos 6 GB de VRAM com o Whisper) e backends Windows/macOS (gravação, injeção no cursor, atalho global, serviço). Decidido 2026-11-30 (Lucas + painel argon): a separação por plataforma só nasce junto com o segundo backend, testado numa máquina Windows real — nada escrito às cegas.
*Why* — o ditado é útil em qualquer máquina onde o workspace roda; hoje é assimétrico (só Linux).
*Done when* — `dictate install` passa o Verify de `SETUP-dictation.md` numa máquina Windows, ou o gatilho `"bot ..."` / atalho `3C` é entregue.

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
*What* — `ARCHITECTURE.html` redrawn as a list ordered by colour and symbol, where the page now puts a big mostly-empty table. Next deliverable is the Claude Design prompt for that session, and it has to resolve one conflict: Lucas wants per-file reads per session on this page, and that is the one number that breaks its determinism — it is regenerated at every close and must change only when the workspace does.
*Why* — three drawings answered *what is there*; Lucas read this one 2026-09-15 and ruled it an inventory with better manners.
*Done when* — he reads it at a glance and the shapes that fail are deleted.

## Portability — would this work on a machine that is not Lucas's

**🟡 the port grew the workspace and the payment is still short** — *after the ablation, not before*
*What* — the cut that funds the port, from the top of `core/run tools/wos/size --weighted` down. The instrument names the candidate and it is **this file**, so draining the roadmap and paying the debt are one job.
Next related-fix candidates: `core/hooks/SPECS.md`, added `feature_law.py` commentary and tools concentrated in `core/tools/wos/` (INBOX 26 Sep / 5 Oct).
*Why* — `core/norms/reduce.md`: a session leaves fewer lines than it found. The port was worth every line; that is a reason to pay, not a reason not to.
The instrument that names candidates is `publish/repo --orphans`: every tracked file no feature claims, a stronger question than "who reads this" — `size --weighted` ranks what a session opens, this ranks what nothing can say a purpose for. It read 659 on 2026-09-15 and **10** on 2026-09-16, because most of those were claims the registry had not written; what is left is the real list.
*Done when* — the **weighted** total falls: lines SERVED per session, not lines on disk. The disk number can be paid by deleting a file nobody opens, which nearly took `core/experiments/` — 11% of the lines, zero reads in 88 sessions, and **the WOS paper's data. The cut never comes from there**
(Lucas, 2026-09-15). Several sessions; re-run the instrument rather than quoting a figure here. [machine-consistency] Inventory loose files, Downloads and repository inconsistencies before proposing verified cleanup (Lucas, INBOX 30 Oct).

**🔴 the install is a document a person executes, and it should be an interview**
*What* — `SETUP.md` driven as a deterministic decision tree: a fixed set of questions that maps what this person actually wants installed, then emits a plan their own harness executes across however many sessions it takes. Lucas, INBOX 2026-09-18.
*Why* — the contract today is prose the reader has to route themselves, and every branch in it is a question only they can answer (which harness, which of the 82 features, what is already on the machine). `/install` already checks and executes; what is missing is the part that asks. Deterministic and not a chat: the same answers must produce the same plan, or it is one more thing to verify.
*Done when* — a person who has never seen this workspace answers the questions and gets a plan naming every step, and `/install` runs it.

**🟡 the platform boundary's last answer needs one session run from inside Windows**
*What* — manager names for the 3 `apt` rows (`poppler-utils`, `tesseract-ocr`, `ddgr`). The file's own head only lets a row claim `system` once the name is VERIFIED on the other managers.
*Why* — a row claiming a portability nobody checked is the false green these checks exist to end.
Unblocked 2026-09-15: the machine is dual boot and `/mnt/windows` is that install mounted, so the block was never "no Windows" but "not booted into it". From **WSL2** on that side the hooks run unchanged — they are `sh core/run` — and `winget.exe` is reachable by interop. A native port with no WSL is a different item, blocked on the `sh` in each shim.
*Done when* — each of the three is `system` with a verified name, or stays `apt` with the reason.
One session from Windows does it: WSL2 + Ubuntu, clone, `/install`, read the names out of `winget.exe search` / `choco search`. `SETUP.md` names no operating system today, so what that session discovers goes back into it as a step.
The other two answers are in: `is_owner_only()` reads the ACL back rather than trusting `st_mode`, and `core/tools/deps.txt` carries a `floor` column — a floor, not a ceiling, because the failure is a distro shipping something too old, never a release from the future.

## Workers — who else can do the work

One delegation policy for outside workers and harness subagents: [core/ROADMAP-workers.md](core/ROADMAP-workers.md).

## Deferred — real work, deliberately not now

- **`academy/` as a satellite repo** (Lucas, 2026-09-18) — **reopen when the ablation has a per-feature verdict**, not before. What it would buy is an independent commit lane, which is a real cost paid today: two sessions share one index, and one session's half-written tree refuses the other's commits. What it would cost, measured: 20 hook and tool files name `academy/` directly, 10 of 38 goal files point into it, and `brain/goals/teaching-materials.md` — third-most served file in the workspace — is built out of pointers into it. The only argument available now is lines on disk (18% of the corpus), which is the number this workspace rejects.
- **`core/flows/` and `core/agents/`** (Lucas, 2026-08-25) — wait until v1 repo is tight.
- **Anything a nested repo owns** — each keeps its own `ISSUES.md` and fixes its own findings.
- **`[gdrive-integration]`, `[offline-resilience]`, serious OCR** — content/infrastructure, not repo.
- **One `WOS_SESSION_ID` for every harness** (panel recommended, Lucas deferred, 2026-11-10) — **reopen when a drift warning goes missing** on Copilot, opencode or Antigravity; without it, a commit there loses only that warning.

## Rejected

Twenty-six killed items are in git, not here: `git log -S'## Rejected' -- ROADMAP.md`. A tombstone stops earning its line once nobody who might revive the item remembers it, and this is the heaviest file in the workspace — one nobody needs is read by everyone. The six of 2026-09-14 and the four of 2026-09-15 joined them on 2026-09-17 (Lucas): the git log IS the other place, and this section keeps the pointer rather than the list.

- **Ditado sempre no clipboard, ou só quando não há foco** — 2026-11-30 (Lucas + painel argon): sempre apaga o que estava copiado; o foco do IBus mente em Electron/XWayland. Ficou `dictate repeat` (`Alt+Shift+V`).
- **Naive Bayes nos .md do workspace para STT e streaming Whisper ao vivo (1B)** — 2026-12-03 (Lucas + painel sonnet-agy): o Naive Bayes aprendeu viés de registro ("tá"/"eu" → `sessão`) e errou `seção 3` no corpus real (14/14 acertos com regras declarativas 3A-1 em `vocab.json`); streaming ao vivo piora alucinação/pontuação e disputa foco e VRAM.
- **Corte de silêncio final por RMS (`trim_trailing_silence`) e `hotwords` do Whisper junto com `initial_prompt` no `large-v3-turbo`** — 2026-12-03 (Lucas + painel sonnet-agy): limiar RMS fixo/adaptativo cortou finais válidos (10/10 amostras, voz em p50=60–235 RMS) onde o Silero VAD padrão (2000/400 ms) já trata silêncio; `hotwords` concatena lista seca em `<|startofprev|>` acima de 223 tokens, derrubando `avg_logprob` (-0,25 a -1,34) e induzindo loops.
- **Adopting LoopForge, and a worker heartbeat** — 2026-11-21 (Lucas, panel unanimous): LoopForge is Docker + MySQL beside a craft that already relays files, so its ideas are borrowed, not the platform. A heartbeat says the process lives, not that it progresses; the timeout that kills the process group is the guard. The canary is `echo 'Reply OK.' | core/run tools/delegate/ask --only <worker> -`, never a flag of its own.
- **TextFold resumido por LLM e `jevgrep` SaaS para `.md` vivos do workspace** — 2026-12-04 (Lucas + sessão `read-lod`): substituídos por LOD determinístico L0/L1/L2 em Python (`md_lod.py`, 0 custo LLM, 0 drift); `layagrep` local calibrado segue em avaliação.
- **Novos wrappers "mastigadores" (chewers) para Bash e truncamento cego em `tool.execute.after`** — 2026-12-03 (painel `sol` + `sonnet-agy` unânime): 98% (1.053/1.075) dos `head` recentes no Claude Code já são `| head` e wrappers sem tabela no `AGENTS.md` não têm descoberta; truncamento cego sem arquivo recuperável induz reexecuções.
- **Stubs de leitura gerados em disco (`interface-stubs`: `.pyi`/`.d.ts`/`.dart.api`/`.texif` via `stubgen`/`tsc`) e 3º nível `.summary.py` separado** — 2026-12-07 (Lucas): substituídos por LOD determinístico unificado de 2 níveis com Interface Rica sob demanda em `wos-lod/` (0,28–0,64 ms frio, 0,03 ms hit, −58% a −99,999% bytes, 100% cobertura sem subprocessos nem drift).
- **8 normas sempre-carregadas em `AGENTS.md` (`cap`, `storage`, `improve`, `links`, `acronyms`, `symmetry`, `edit`, `deletion`)** — 2026-12-07 (Lucas): `cap`/`storage`/parte de `improve` já têm gate executável (mensagens movidas para `size-gate.py`/`line_counts.py`), `links` foi para `academy/CONTEXT.md`, `edit`+`deletion` fundidas em `reduce.md`, e `acronyms`/`symmetry` removidas por baixa aderência/diluição de atenção; `AGENTS.md` caiu de 14→6 normas (−55% no bloco, −44,7% no arquivo).
- **Modo `full` legado de `context-inject` (tabelas de roteamento completas de todos os ancestrais)** — 2026-12-07 (Lucas): substituído pelo modo `full` híbrido (`context_inject.py`: apenas *head* dos `CONTEXT.md` ancestrais + *completo* no `nearest`, com upgrade `routing_only` ao visitar um ancestral diretamente), evitando pagar tabelas de pastas-irmãs nunca visitadas.
- **Braço `none` mantendo arquivos `CONTEXT.md` no disco e ablação D3 sem fechar bypass via `Bash`** — 2026-12-08 (Lucas + forense `exp-2026-12-07`): 9/9 Claude `none` e 3/9 Codex `none` leram `CONTEXT.md` voluntariamente por `cat`, enquanto `opus`/`sonnet`/`codex` furaram D3 via `Bash` (`ctx=0`), invalidando o contraste experimental.
- **Injeção automática de tabelas `routing:` em D3 (`INJECT_MAX_ROWS=15`) e numeração forçada `01_`/`02_` do ICM no WOS** — 2026-12-08 (Lucas + estudo `RinDig/icm-architect`): 78,7% dos bytes de `CONTEXT.md` eram tabelas de roteamento; D3 agora entrega apenas o `head` micro-ICM (1–3 linhas de invariantes + ponteiro), mantendo `routing:` no disco sob demanda, sem forçar numeração de pipeline linear num repo híbrido.

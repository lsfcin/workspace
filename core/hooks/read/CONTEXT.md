# read
> Who must read what before touching a folder — and who gets handed it instead.

Two directions, one subject. **Gates force a read**: the CONTEXT.md chain, the interface stub, the module spec. **[`agent-context.py`](agent-context.py) supplies one** — subagents are exempt from the chain gate ([`SPECS.md`](../SPECS.md), ruled 2026-08-15), which moves the duty of briefing a worker onto the orchestrator, and that hook is what stops the duty being a discipline nobody keeps. It induces, never blocks.

[`chain.py`](chain.py) holds the one definition both directions need: a path's CONTEXT.md chain, the workspace paths named in a blob of text, and a CONTEXT.md's own `>` summary line. It was two copies before, already drifted on whether the chain starts at the target or its parent.

<!-- routing:start -->
## Routing

| File | Interface | API | Description |
|------|-----------|-----|-------------|
| [`agent-context.py`](agent-context.py) | [`agent-context.pyi`](agent-context.pyi) | `blob_file`, `collect`, `inject`, `main` | PreToolUse: Agent (collect) + SubagentStart (inject) — hand a worker the context for the paths it was pointed at, so the orchestrator does not have to remember to. |
| [`bash-context-gate.py`](bash-context-gate.py) | [`bash-context-gate.pyi`](bash-context-gate.pyi) | `main` | PreToolUse: Bash — require the nearest CONTEXT.md for writes, or the full chain in full scope. Known residual hole: writes inside an interpreter (e.g. python -c "open(path, 'w')") escape. |
| [`chain.py`](chain.py) | [`chain.pyi`](chain.pyi) | `context_chain`, `interface_state`, `blocking_interface`, `prerequisites`, `paths_in` | chain.py — the CONTEXT.md chain of a path, and the workspace paths named in a blob of text. |
| [`code_lod.py`](code_lod.py) | [`code_lod.pyi`](code_lod.pyi) | `lod_dir`, `build_py_ast`, `write_code_lod`, `source_from_lod`, `record_lod_event` | Deterministic Level-of-Detail (interface/summary) cache and telemetry for code files. |
| [`context-gate.py`](context-gate.py) | [`context-gate.pyi`](context-gate.pyi) | `target_path`, `main` | PreToolUse: Read|Edit|Write|Grep|NotebookEdit — require the nearest CONTEXT.md for writes, or the full chain for all access in full scope. Reads are recorded by context-tracker.py. |
| [`context-tracker.py`](context-tracker.py) | [`context-tracker.pyi`](context-tracker.pyi) | `main` | PostToolUse: Read — record CONTEXT.md/SPEC.md reads (consumed by context-gate.py / bash-context-gate.py / spec-read-gate.py) and interface-file reads (consumed by pre-read.py: interface read unlocks its source; and by pdf-gate.py: a PDF's twin read unlocks the PDF). ROADMAP-verify.md W1. |
| [`handoff-gate.py`](handoff-gate.py) | [`handoff-gate.pyi`](handoff-gate.pyi) | `handoffs_in`, `refuse`, `main` | PreToolUse: Read + Write + Bash — a handoff is opened by taking it. Every other way in is refused with the one command that does it. |
| [`md-read-lod.py`](md-read-lod.py) | [`md-read-lod.pyi`](md-read-lod.pyi) | `main` | PreToolUse: Read — serve a deterministic LOD outline before full reads of long Markdown files. |
| [`md_lod.py`](md_lod.py) | [`md_lod.pyi`](md_lod.pyi) | `needs_lod`, `build_lod`, `write_lod_file` | Deterministic Level-of-Detail (L0/L1) outline generator for long Markdown files. |
| [`pdf-gate.py`](pdf-gate.py) | [`pdf-gate.pyi`](pdf-gate.pyi) | `reads_raw`, `pdfs_in`, `engine_installed`, `refuse`, `main` | PreToolUse: Read + Bash — a PDF is read through its twin. Fresh twin: the PDF is blocked until the twin is read, which unlocks it. Missing or stale: refused with the command that makes it, or let through when no engine is installed. |
| [`pre-read.py`](pre-read.py) | [`pre-read.pyi`](pre-read.pyi) | `codegraph_root`, `remind`, `main` | PreToolUse: Read — block a source read while its interface stub is current. Current stub: hard block (exit 2), the stub must be read first. Stale: warn and allow. |
| [`read_matrix.py`](read_matrix.py) | [`read_matrix.pyi`](read_matrix.pyi) | `column`, `enabled`, `record`, `load`, `fold` | How often each file was READ, per day, for the last year — counted at the moment of the read. |
| [`spec-read-gate.py`](spec-read-gate.py) | [`spec-read-gate.pyi`](spec-read-gate.pyi) | `find_spec_module`, `block`, `remind`, `main` | PreToolUse: Edit|Write — a spec-locked module (its CONTEXT.md carries `> spec:` and the referenced SPEC.md header is `status: locked`) requires that SPEC.md be Read this session before editing the module's files. See code/ROADMAP-spec-drive.md. |
<!-- routing:end -->

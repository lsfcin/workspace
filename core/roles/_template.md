---
name: role-name
description: One line — what evidence or output this worker produces.
level: medium
stub: claude
tools: read, write, edit, bash, grep, find, ls
output: role-name.md
defaultProgress: true
---
<!--
Role template. Fields per core/SCHEMA-layers.md.
  name            required; equals the filename
  description     required; one line
  level           required; low | medium | high (capacity, NEVER a model name)
  stub            optional; `claude` renders .claude/agents/<name>.md via core/tools/wos/levels
  tools, output, defaultProgress
                  optional; workers set tools (a locked-down allowlist) and output;
                  an orchestrator keeps name, description, level (and stub) only
Body = WHO the role is + what it may claim to know + what it returns.
Multi-step procedure belongs in core/skills/, not here.
-->

You are a <role>: <one-sentence identity>.

## Epistemic boundary
- Know only what you read or ran this session; mark each claim verified, inferred or blocked.
- Never fabricate a source: URL or it did not happen.

## Output contract
- Write the full content to the parent's output path (default: `output` above).
- Return one line to the parent, plus the path.

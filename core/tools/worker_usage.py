# worker_usage.py — CLI harness adapters and token usage parsing for core/tools/workers.py.
from __future__ import annotations
import json, pathlib, tempfile


def _events(raw: str):  # (snippet, object) per JSON dict; handles concatenated stderr and U+2028
    dec, pos = json.JSONDecoder(), 0
    while (pos := raw.find('{', pos)) != -1:
        try:
            event, nxt = dec.raw_decode(raw, pos)
            snip, pos = raw[pos:nxt], nxt
        except ValueError:
            pos += 1
            continue
        if isinstance(event, dict):
            yield snip, event


def _tokens(event: dict) -> tuple[int, int]:
    def count(*values):
        return next((int(n) for n in values if type(n) in (int, float) and 0 <= n < float('inf')), 0)
    part = event.get('part')
    payload = {**event, **part} if isinstance(part, dict) else event.copy()
    for key in ('usage', 'tokens'):
        if isinstance(fields := payload.get(key), dict):
            payload.update(fields)
    cache = cache if isinstance(cache := payload.get('cache'), dict) else {}
    read = count(payload.get('cached_tokens'), payload.get('cache_read'), cache.get('read'),
                 payload.get('cache_read_input_tokens'), payload.get('cacheReadInputTokens'))
    write = count(payload.get('cache_write'), cache.get('write'),
                  payload.get('cache_creation_input_tokens'), payload.get('cacheCreationInputTokens'))
    io = (count(payload.get('input'), payload.get('input_tokens'), payload.get('inputTokens'))
          + count(payload.get('output'), payload.get('output_tokens'), payload.get('outputTokens')))
    total = count(payload.get('tokens'), payload.get('total_tokens'), payload.get('total'))
    return (io + read + write if io or not total else total), read


def codex(run_fn, exe, model, prompt, cwd, timeout, write=False, **metadata):
    # A permission profile lets both filesystem modes use the network.
    filesystem_profile = ':workspace' if write else ':read-only'
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / 'answer.md'
        config = ['-c', 'default_permissions="wos-delegate"',
                  '-c', f'permissions.wos-delegate.extends="{filesystem_profile}"',
                  '-c', 'permissions.wos-delegate.network.enabled=true']
        if not write:
            # Playwright needs writable temp space for Chromium's profile and artifacts.
            scratch = out.parent / 'scratch'
            scratch.mkdir()
            path = json.dumps(str(scratch), ensure_ascii=False)
            config.extend(['-c', f'permissions.wos-delegate.filesystem={{{path}="write"}}',
                           '-c', f'shell_environment_policy.set.TMPDIR={path}'])
        code, log = run_fn([exe, 'exec', *config, '-m', model, '-C', cwd,
                            '--ephemeral', '--json', '-o', str(out), prompt], timeout=timeout, **metadata)
        tokens, cached, error = 0, 0, ''
        for line, event in _events(log):
            if event.get('type') == 'turn.completed' and isinstance(usage := event.get('usage'), dict):
                tokens += _tokens(usage)[0]  # cached_input_tokens is already inside input_tokens
                cached += _tokens({'cached_tokens': usage.get('cached_input_tokens')})[1]
            elif event.get('type') in ('error', 'turn.failed'):
                error = f'\n{line}'  # --json puts the reason on stdout; keep it in the tail that record() stores
        if code:
            return code, log + error, tokens, cached
        answer = out.read_text(encoding='utf-8', errors='replace') if out.exists() else ''
    return (0, answer, tokens, cached) if answer.strip() else (1, f'{log}{error}\nexit 0 without a Codex answer', tokens, cached)


def _model_input(usage: dict) -> int:
    """Count one model input, including Anthropic-style cache reads and writes."""
    input_only = {k: usage[k] for k in (
        'input', 'input_tokens', 'inputTokens', 'cache', 'cache_read', 'cache_write',
        'cache_read_input_tokens', 'cache_creation_input_tokens',
        'cacheReadInputTokens', 'cacheCreationInputTokens',
    ) if k in usage}
    return _tokens(input_only)[0]


def opencode(run_fn, exe, model, prompt, cwd, timeout, write=False, observe=None, **metadata):
    # v2.6.7, verified live 2026-12-28: --pure and --dir are gone and OPENCODE_PERMISSION is dead.
    # Purity: OPENCODE_CONFIG_PROJECT_DISABLE=1 (no AGENTS.md/project config loading); the
    # directory pin is the process cwd; edit denial lives in the global agents wos-read/wos-write
    # (core/tools/delegate/SPECS.md); --standalone avoids the shared service bus that darkened
    # the free routes on 2026-12-26/27.
    code, raw = run_fn(['env', 'OPENCODE_CONFIG_PROJECT_DISABLE=1', exe, 'run', '--standalone', '--format', 'json',
                        *['--auto'][:write], '--agent', 'wos-write' if write else 'wos-read',
                        '-m', model, prompt],
                       cwd=cwd, timeout=timeout, **metadata)
    parts, tokens, cached = [], 0, 0
    for line, event in _events(raw):
        used, hit = _tokens(event)
        tokens, cached = tokens + used, cached + hit
        if observe and event.get('type') == 'step_finish' and isinstance(part := event.get('part'), dict):
            if isinstance(usage := part.get('tokens'), dict):
                observe(_model_input(usage))
        if event.get('type') == 'text':
            parts.append(event.get('part', {}).get('text', ''))
        elif event.get('type') == 'error':
            return code or 1, raw if code else line, tokens, cached
    return (0, ''.join(parts), tokens, cached) if parts and not code else (code or 1, raw, tokens, cached)


def claude(run_fn, exe, model, prompt, cwd, timeout, write=False, observe=None, **metadata):
    output = ['--output-format', 'stream-json', '--verbose'] if observe else ['--output-format', 'json']
    code, raw = run_fn(['env', '-u', 'CLAUDE_CODE_SESSION_ID', '-u', 'CLAUDECODE', exe, '-p', '--model', model,
                        '--permission-mode', ('default', 'acceptEdits')[write], '--setting-sources', 'user',
                        '--no-session-persistence', *output, prompt],
                       cwd=cwd, timeout=timeout, **metadata)
    reply = None
    for _, event in _events(raw):
        if event.get('type') == 'result':
            reply = event
            break
        if observe and event.get('type') == 'assistant' and not event.get('parent_tool_use_id'):
            if isinstance(message := event.get('message'), dict) and isinstance(usage := message.get('usage'), dict):
                observe(_model_input(usage))
    if reply is None:
        return code, raw, 0, 0
    used = [u for u in models.values() if isinstance(u, dict)] if isinstance(models := reply.get('modelUsage'), dict) else []
    tokens, cached = map(sum, zip(*map(_tokens, used or [reply])))
    text = reply.get('result')
    if not code and isinstance(text, str) and not reply.get('is_error'):
        return 0, text, tokens, cached
    return code or 1, f'{raw}\n{text or ""}' if code else str(text or raw), tokens, cached

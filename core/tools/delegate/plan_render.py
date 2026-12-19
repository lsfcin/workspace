# plan_render.py — compact markdown rendering for delegation plans.
from __future__ import annotations

import re
from contextlib import suppress

from delegation import DEFAULT_BUDGET_TOKENS
from pool import number


def format_tok(value: float | int) -> str:
    """Format a token estimate in at most 8 characters."""
    n = float(value or 0)
    if n <= 0:
        return '0'
    if n >= 1_000_000:
        return f'{n / 1_000_000:.1f}M'.replace('.0M', 'M')[:8]
    if n >= 1_000:
        return f'{n / 1_000:.1f}k'.replace('.0k', 'k')[:8]
    return f'{n:g}'[:8]


def _dur(seconds: float) -> str:
    if seconds >= 3600:
        return f'{seconds / 3600:.0f}h'
    if seconds >= 60 and seconds % 60 == 0:
        return f'{int(seconds // 60)}m'
    return f'{seconds:g}s'


def format_eta(expect_s: float | int, cap_s: float | int) -> str:
    """Format expected/cap duration in at most 8 characters."""
    e, c = float(expect_s or 0), float(cap_s or 0)
    out = f'{_dur(e)}/{_dur(c)}'
    if len(out) <= 8:
        return out
    return f'{round(e / 60)}m/{round(c / 60)}m'[:8]


def _one_line(value) -> str:
    return ' '.join(str(value).split())


def context_band(raw: dict, session_id: str, cwd: str) -> str | None:
    """Read the latest recorded context without requiring a transcript or statusline."""
    if not re.fullmatch(r'[A-Za-z0-9_-]+', session_id):
        return None
    with suppress(ImportError, OSError, ValueError, TypeError, AttributeError):
        import transcript
        from file_law import load_limits
        from statusline import remembered

        path = transcript.find(raw, session_id, cwd)
        ctx = transcript.last_context(path) if path else remembered(session_id)[0]
        limits = [limit for key, limit in load_limits().items() if key.startswith('CTX_') and limit > 0]
        if ctx > 0 and limits:
            reached = max((limit for limit in limits if limit <= ctx), default=0)
            return f'≥{format_tok(reached)}' if reached else f'<{format_tok(min(limits))}'
    return None


def format_run_strip(plan_id: str, step: dict, *, context_band: str | None = None) -> str:
    """Render a routed plan step or run row, with an optional orchestrator band."""
    step_id = step.get('step_id') or step['id']
    route = step['route']
    if (model := step.get('model')) and model != '-':
        route += f'/{model}'
    budget = step.get('budget_tokens', DEFAULT_BUDGET_TOKENS)
    fields = [f'{step_id} → {route}', f'plan {plan_id}', f'worker budget {format_tok(budget)}']
    if context_band:
        fields.append(f'orch {context_band}')
    return ' · '.join(map(_one_line, fields))


def _cell(value, *, truncate: bool = True) -> str:
    value = _one_line(value)
    if truncate and len(value) > 90:
        value = value[:89] + '…'
    return value.replace('|', '&#124;')


def format_plan(plan: dict, *, details: bool = False) -> str:
    """Render the legacy table or the CLI's task list, index, and routing notes."""
    steps = plan['steps']
    lines = ['Plan ' + plan['plan_id']]
    if details:
        lines.extend(['', '### Tasks', ''])
        for s in steps:
            task = s.get('task') or s.get('contract') or '-'
            lines.append(f'- {s["id"]}: {_one_line(task)}')
        lines.append('')
    lines.extend(['| ID / Task | Role | Contract | Route (Pool) | ~Tok | ETA / Cap |',
                  '|---|---|---|---|---:|---:|'])
    for s in steps:
        task = s.get('task') or '-'
        index = s['id'] if details else f'{s["id"]} / {task}'
        route = f'{s["route"]} ({s["pool"]})' if s['route'] != '-' else 'blocked'
        if not details and s.get('pin') == s['route'] and s.get('reason'):
            route += f' — {s["reason"]}'
        contract = s.get('contract') or '-'
        fields = [
            s['role'],
            'inline' if '\n' in contract else contract,
            route,
            format_tok(s.get('expect_tok', 0)),
            format_eta(s.get('expect_s', 0), s.get('cap_s', 0)),
        ]
        lines.append('| ' + ' | '.join([_cell(index, truncate=details), *map(_cell, fields)]) + ' |')
    notes = _routing_notes(steps) if details else []
    if notes:
        lines.extend(['', '### Routing notes', '', *notes])
    lines.extend(f'\nWarning: {w}' for w in plan.get('warnings', ()))
    if details:
        lines.extend(['', 'Note: print this table verbatim to the user (do not translate or alter columns).'])
    return '\n'.join(lines)


def _routing_notes(steps: list[dict]) -> list[str]:
    notes = {}
    for s in steps:
        if s.get('kind', 'worker') != 'worker':
            continue
        route = s['route']
        reason = ' '.join(s.get('reason', '-').split())
        note = f'{route} — {reason}'
        alternatives = [r['worker'] for r in s.get('candidates', ()) if r['worker'] != route]
        if alternatives:
            note += ' · alts: ' + ', '.join(alternatives)
        elif route == '-' and (rejected := s.get('rejected')):
            note += ' · rejected: ' + ', '.join(f'{worker} ({why})' for worker, why in list(rejected.items())[:3])
        notes.setdefault(note, []).append(s['id'])
    return [f'- {", ".join(ids)}: {note}' for note, ids in notes.items()]


def format_plan_diff(plan: dict, runs: list[dict]) -> str:
    """Render each planned step with its latest matching run in log order."""
    def route_label(route, pool_name):
        return f'{route} ({pool_name})' if pool_name not in (None, '', '-') else route

    latest = {run['step_id']: run for run in runs}
    lines = ['| ID | Role | Worker | Status | Time |', '|---|---|---|---|---:|']
    for step in plan['steps']:
        run = latest.get(step['id'], {})
        status = (run.get('status') or '-') if run else 'skipped'
        planned_route = step.get('planned_route', step.get('route', '-'))
        planned_pool = step.get('planned_pool', step.get('pool'))
        planned = 'blocked' if planned_route == '-' else route_label(planned_route, planned_pool)
        worker, duration = planned, '-'
        if not run:
            status = '-'
        elif status != 'waived':
            actual = route_label(run.get('route') or '-', run.get('pool') or step.get('pool'))
            if actual != planned:
                worker = f'{planned_route} → {run.get("route") or "-"}'
            if (seconds := number(run.get('actual_s'))) is not None:
                duration = f'{seconds:.1f}s'
        fields = (step['id'], step.get('role', '-'), worker, status, duration)
        lines.append('| ' + ' | '.join(map(_cell, fields)) + ' |')
    return '\n'.join(lines)


def format_quota_thermometer(pools: dict[str, dict]) -> str:
    """Render quota snapshots for metered pools with at least one known window."""
    def bar(used):
        if used is None:
            return '-'.rjust(6) + ' ' * 11
        filled = int(min(used, 100) // 10)
        return f'{used:5.1f}% {"█" * filled}{"░" * (10 - filled)}'

    rows = []
    for name in sorted(name for name in pools if name and name not in ('-', 'free')):
        row = pools[name]
        short, weekly = number(row.get('used_5h_pct')), number(row.get('used_pct'))
        if short is not None or weekly is not None:
            fields = (bar(short), bar(weekly), _cell(name), _cell(row.get('source') or '-'))
            rows.append('| ' + ' | '.join(fields) + ' |')
    return '\n'.join(['| 5h | Weekly | Pool | Source |', '|---|---|---|---|', *rows]) if rows else ''

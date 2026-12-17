# plan_render.py — compact markdown rendering for delegation plans.
from __future__ import annotations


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


def format_plan(plan: dict, *, details: bool = False) -> str:
    """Render the legacy table or the CLI's task list, index, and routing notes."""
    def one_line(value) -> str:
        return ' '.join(str(value).split())

    def cell(value, *, truncate: bool = True) -> str:
        value = one_line(value)
        if truncate and len(value) > 90:
            value = value[:89] + '…'
        return value.replace('|', '&#124;')

    steps = plan['steps']
    lines = ['Plan ' + plan['plan_id']]
    if details:
        lines.extend(['', '### Tasks', ''])
        for s in steps:
            task = s.get('task') or s.get('contract') or '-'
            lines.append(f'- {s["id"]}: {one_line(task)}')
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
        lines.append('| ' + ' | '.join([cell(index, truncate=details), *map(cell, fields)]) + ' |')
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

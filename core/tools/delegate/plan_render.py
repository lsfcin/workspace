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


def format_plan(plan: dict) -> str:
    """Render a plan as a compact 6-column markdown table."""
    lines = [
        'Plan ' + plan['plan_id'],
        '| ID / Task | Role | Contract | Route (Pool) | ~Tok | ETA / Cap |',
        '|---|---|---|---|---:|---:|',
    ]

    def cell(value) -> str:
        text = ' '.join(str(value).split())
        return (text if len(text) <= 90 else text[:89] + '…').replace('|', '&#124;')

    for s in plan['steps']:
        route = f'{s["route"]} ({s["pool"]})' if s['route'] != '-' else 'blocked'
        fields = [
            f'{s["id"]} / {s.get("task", "-")}',
            s['role'],
            s.get('contract', '-'),
            route,
            format_tok(s.get('expect_tok', 0)),
            format_eta(s.get('expect_s', 0), s.get('cap_s', 0)),
        ]
        lines.append('| ' + ' | '.join(map(cell, fields)) + ' |')
    return '\n'.join(lines + [f'\nWarning: {w}' for w in plan.get('warnings', ())])

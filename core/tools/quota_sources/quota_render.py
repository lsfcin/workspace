# quota_render.py — compact human table renderer for universal quota snapshots.
from itertools import groupby
from operator import itemgetter

from quota_model import parse_utc


def _duration(seconds: float) -> str:
    minutes, sec = divmod(max(0, int(seconds)), 60)
    hours, minute = divmod(minutes, 60)
    days, hour = divmod(hours, 24)
    return f'{days}d{hour}h' if days else f'{hour}h{minute}m' if hour else f'{minutes}m' if minutes else f'{sec}s'


def render_human(snapshot: dict) -> str:
    now = parse_utc(snapshot['generated_at'])
    local, state = now.astimezone(), snapshot['cache_state']
    marker = '' if state == 'live' else f" [{state.replace('_', '-')}]"
    header = f"Quota — {local:%Y-%m-%d %H:%M} ({local.isoformat()[-6:]}){marker}"
    scope = itemgetter('account_id', 'group')
    formats = {'remaining_pct': '{:.0f}%', 'balance_usd': '{:.2f} USD',
               'remaining_requests': '{:g} reqs', 'usage_only': '{:g} (uso)'}
    labels = {'5h': '5h', 'weekly': '7d'}
    ranked = []
    for (account, group), items in groupby(sorted(snapshot['buckets'], key=scope), key=scope):
        buckets = sorted(items, key=lambda b: (not (b['metric'] == '5h' or b['metric'].endswith(':5h')), b['metric']))
        values, resets = [], []
        for b in buckets:
            detail = (b.get('detail') or '').strip()
            value = {'expired': 'vencido', 'unknown': 'desconhecido'}.get(b['status'])
            if value == 'desconhecido' and 'não observável' in detail:
                value = detail
            elif value is None:
                if b['kind'] == 'usage_only' and detail and detail not in ('live', 'cache', 'jsonl-fallback'):
                    value = detail
                else:
                    value = formats[b['kind']].format(b['value'])
            scope_name = b['metric'].rpartition(':')
            raw_win = scope_name[2]
            show_win = b['kind'] == 'remaining_pct' or (len(buckets) > 1 and raw_win in labels)
            window = labels.get(raw_win, raw_win) if show_win else ''
            values.append(value + (f' ({window})' if window else ''))
            resets.append(_duration((parse_utc(b['reset_at']) - now).total_seconds())
                          if b['reset_at'] and b['status'] != 'expired' else '-')
        cached = state in ('cache', 'offline') or any(w.startswith(f'[{account}] ') for w in snapshot['warnings'])
        age = max(b['age_s'] for b in buckets)
        if all(b['status'] == 'unknown' for b in buckets):
            origin = 'desconhecido' if any('não observável' in (b.get('detail') or '') for b in buckets) else 'sem amostra'
        elif cached:
            origin = 'cache'
        elif any(b.get('detail') == 'jsonl-fallback' for b in buckets):
            origin = 'jsonl-fallback'
        else:
            origin = 'live'
        blocked = any(b['status'] in ('unknown', 'expired') or (b['value'] == 0 and b['kind'] != 'usage_only') for b in buckets)
        ranked.append((not blocked, account, group, ' · '.join(values), ' / '.join(resets), f'{origin} ({_duration(age)})'))
    rows = [('CONTA', 'GRUPO / ESCOPO', 'DISPONÍVEL', 'RESET', 'ORIGEM / IDADE'), *(row[1:] for row in sorted(ranked))]
    widths = [max(min_w, max(len(r[i]) for r in rows)) for i, min_w in enumerate((8, 18, 22, 12))]
    columns = '  '.join(f'{{:<{w}}}' for w in widths) + '  {}'
    return '\n'.join([header, *(columns.format(*r) for r in rows),
                      *(f'Aviso — {w}' for w in snapshot['warnings'])])

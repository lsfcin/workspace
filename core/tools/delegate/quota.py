# Live 5h and weekly quota sampler into pools.tsv.
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pool
import workers

BUCKETS = {
    'agy-gemini-pro': 'agy-gemini-pro', 'gemini-pro': 'agy-gemini-pro', 'pro': 'agy-gemini-pro',
    'agy-gemini-flash': 'agy-gemini-flash', 'gemini-flash': 'agy-gemini-flash', 'flash': 'agy-gemini-flash',
    'agy-3p': 'agy-3p', '3p': 'agy-3p', 'third-party': 'agy-3p', 'third_party': 'agy-3p',
    'codex': 'codex', 'claude-code': 'claude-code', 'claude': 'claude-code',
}
DURATION = re.compile(r'(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?')
PCT = r'(\d+(?:\.\d+)?)\s*%'


def parse_reset(value, now=None) -> str:
    if value in (None, '', '-'):
        return '-'
    text = str(value).strip().rstrip('.,;)')
    try:
        return pool.utc(text).isoformat()
    except ValueError:
        pass
    match = DURATION.fullmatch(text)
    if match and any(match.groups()):
        d, h, m, s = (int(g or 0) for g in match.groups())
        return (pool.utc(now) + dt.timedelta(days=d, hours=h, minutes=m, seconds=s)).isoformat()
    return '-'


def _normalize_entry(entry: dict, now=None, source='agy') -> dict:
    w = entry.get('weekly') if isinstance(entry.get('weekly'), dict) else {}
    h5 = next((entry[k] for k in ('5h', 'five_hour', 'rolling_5h') if isinstance(entry.get(k), dict)), {})
    used_w = pool.number(w.get('used_pct', entry.get('used_pct', entry.get('weekly_pct'))))
    used_5h = pool.number(h5.get('used_pct', entry.get('used_5h_pct', entry.get('5h_pct'))))
    return {
        'window': entry.get('window', 'weekly'),
        'used_pct': used_w if used_w is not None else '-',
        'reset_at': parse_reset(w.get('reset_at', entry.get('reset_at', entry.get('weekly_reset_at'))), now),
        'used_5h_pct': used_5h if used_5h is not None else '-',
        'reset_5h_at': parse_reset(h5.get('reset_at', entry.get('reset_5h_at')), now),
        'sampled_at': pool.utc(now).isoformat(),
        'source': entry.get('source', source),
    }


def _parse_text(text: str, now=None, source='agy') -> dict[str, dict]:
    out = {}
    for line in text.splitlines():
        low = line.lower()
        name = next((BUCKETS[k] for k in BUCKETS if k in low), None)
        if not name:
            continue
        w_m = re.search(rf'(?:weekly|week|7d)\D*{PCT}', low)
        h_m = re.search(rf'(?:5h|5\s*h|five.?hour)\D*{PCT}', low)
        r_w = re.search(r'(?:weekly|week|7d)[^,\n]*?resets?\s+(?:in\s+)?([0-9dhms]+|\S+)', low)
        r_h = re.search(r'(?:5h|5\s*h|five.?hour)[^,\n]*?resets?\s+(?:in\s+)?([0-9dhms]+|\S+)', low)
        out[name] = _normalize_entry({
            'used_pct': w_m.group(1) if w_m else '-',
            'reset_at': r_w.group(1) if r_w else '-',
            'used_5h_pct': h_m.group(1) if h_m else '-',
            'reset_5h_at': r_h.group(1) if r_h else '-',
        }, now, source)
    return out


def _parse_agy_groups(groups: list, now=None, source='agy') -> dict[str, dict]:
    out = {}
    for grp in groups:
        if not isinstance(grp, dict):
            continue
        name = str(grp.get('name', '')).lower()
        targets = (('agy-gemini-pro', 'agy-gemini-flash') if 'gemini' in name
                   else ('agy-3p',) if ('claude' in name or '3p' in name or 'gpt' in name) else ())
        if not targets:
            continue
        entry = {}
        for b in grp.get('buckets') or ():
            if not isinstance(b, dict) or b.get('remaining_fraction') is None:
                continue
            used = round((1.0 - float(b['remaining_fraction'])) * 100.0, 1)
            win = str(b.get('window', '')).lower()
            if win == 'weekly':
                entry['used_pct'], entry['reset_at'] = used, b.get('reset_time') or '-'
            elif win == '5h':
                entry['used_5h_pct'], entry['reset_5h_at'] = used, b.get('reset_time') or '-'
        if entry:
            norm = _normalize_entry(entry, now, source)
            for t in targets:
                out[t] = dict(norm)
    return out


def parse_snapshot(raw, now=None, source='agy') -> dict[str, dict]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return _parse_text(raw, now, source)
    if isinstance(raw, dict):
        groups = ((raw.get('command') or {}).get('data') or {}).get('groups') or raw.get('groups')
        if isinstance(groups, list):
            return _parse_agy_groups(groups, now, source)
        items = raw.get('pools') or raw.get('buckets') or raw
        if isinstance(items, dict):
            return {BUCKETS.get(k, k): _normalize_entry(v, now, source)
                    for k, v in items.items() if isinstance(v, dict) and BUCKETS.get(k, k) in BUCKETS.values()}
        raw = items
    if isinstance(raw, list):
        return {BUCKETS.get(name, name): _normalize_entry(item, now, source)
                for item in raw if isinstance(item, dict) and (name := item.get('pool') or item.get('bucket') or item.get('name'))}
    return {}


def _default_run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=20, check=False)
    return proc.returncode, (proc.stdout or proc.stderr or '')


def sample_agy(runner=None, now=None) -> dict[str, dict]:
    exe = workers.find('agy')
    if runner is None and not exe:
        return {}
    code, out = (runner or _default_run)([exe or 'agy', 'usage', '--json'])
    return parse_snapshot(out, now, source='agy') if code == 0 and out.strip() else {}


def sample_all(pools=None, *, runners=None, now=None) -> dict[str, dict]:
    now = pool.utc(now)
    merged = {name: dict(row) for name, row in (pools or {}).items()}
    merged.setdefault('free', {
        'window': 'rolling', 'used_pct': '0', 'reset_at': '-', 'used_5h_pct': '-',
        'reset_5h_at': '-', 'sampled_at': now.date().isoformat(), 'cooldown_until': '-', 'source': 'seed',
    })
    runners = runners or {}
    samples = sample_agy(runners.get('agy'), now)
    for harness, run in runners.items():
        if harness != 'agy':
            code, out = run([harness, 'quota', '--json'])
            if code == 0 and out.strip():
                samples.update(parse_snapshot(out, now, source=harness))
    for name, row in samples.items():
        prev = merged.get(name, {})
        merged[name] = {**prev, **row, 'cooldown_until': prev.get('cooldown_until', '-')}
    return merged


def update_pools(path=pool.STATE / 'pools.tsv', *, runners=None, now=None) -> dict[str, dict]:
    path = Path(path)
    with pool.locked(path.with_suffix('.lock')):
        updated = sample_all(pool.load_pools(path), runners=runners, now=now)
        pool.save_pools(updated, path)
    return updated


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='quota')
    parser.add_argument('--pools', default=str(pool.STATE / 'pools.tsv'))
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    rows = update_pools(Path(args.pools))
    if args.json:
        print(json.dumps(rows, indent=2, sort_keys=True))
    else:
        print(pool._tsv(pool.POOLS, [{'pool': k, **v} for k, v in sorted(rows.items())]), end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

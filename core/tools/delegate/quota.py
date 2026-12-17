# Live 5h and weekly quota sampler into pools.tsv.
from __future__ import annotations

import argparse, datetime as dt, json, os, re, subprocess, sys
from pathlib import Path
for _p in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_p) not in sys.path: sys.path.insert(0, str(_p))
import pool, workers

BUCKETS = {
    'agy-gemini-pro': 'agy-gemini-pro', 'gemini-pro': 'agy-gemini-pro', 'pro': 'agy-gemini-pro', 'codex': 'codex',
    'agy-gemini-flash': 'agy-gemini-flash', 'gemini-flash': 'agy-gemini-flash', 'flash': 'agy-gemini-flash',
    'agy-3p': 'agy-3p', '3p': 'agy-3p', 'third-party': 'agy-3p', 'third_party': 'agy-3p',
    'claude-code': 'claude-code', 'claude': 'claude-code'}
DURATION = re.compile(r'(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?')
PCT = r'(\d+(?:\.\d+)?)\s*%'

def _epoch_iso(val) -> str:
    try: return dt.datetime.fromtimestamp(float(val), tz=dt.timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError): return '-'

def parse_reset(value, now=None) -> str:
    if value in (None, '', '-'): return '-'
    if isinstance(value, (int, float)) and not isinstance(value, bool): return _epoch_iso(value)
    text = str(value).strip().rstrip('.,;)')
    try: return pool.utc(text).isoformat()
    except ValueError: pass
    if re.fullmatch(r'\d{10,12}(?:\.\d+)?', text): return _epoch_iso(text)
    match = DURATION.fullmatch(text)
    if not (match and any(match.groups())): return '-'
    d, h, m, s = (int(g or 0) for g in match.groups())
    return (pool.utc(now) + dt.timedelta(days=d, hours=h, minutes=m, seconds=s)).isoformat()

def _expired(reset, now) -> bool:
    if reset in (None, '', '-'): return False
    try: return pool.utc(reset) <= pool.utc(now)
    except ValueError: return False

def _clear_expired(row: dict, now) -> dict:
    out = dict(row)
    if _expired(out.get('reset_at'), now): out['used_pct'], out['reset_at'] = '0', '-'
    if _expired(out.get('reset_5h_at'), now): out['used_5h_pct'], out['reset_5h_at'] = '-', '-'
    return out

def _normalize_entry(entry: dict, now=None, source='agy') -> dict:
    now_dt = pool.utc(now)
    w = entry.get('weekly') if isinstance(entry.get('weekly'), dict) else {}
    h5 = next((entry[k] for k in ('5h', 'five_hour', 'rolling_5h') if isinstance(entry.get(k), dict)), {})
    used_w = pool.number(w.get('used_pct', entry.get('used_pct', entry.get('weekly_pct'))))
    used_5h = pool.number(h5.get('used_pct', entry.get('used_5h_pct', entry.get('5h_pct'))))
    reset_w = parse_reset(w.get('reset_at', entry.get('reset_at', entry.get('weekly_reset_at'))), now_dt)
    reset_5h = parse_reset(h5.get('reset_at', entry.get('reset_5h_at')), now_dt)
    if _expired(reset_w, now_dt): used_w, reset_w = None, '-'
    if _expired(reset_5h, now_dt): used_5h, reset_5h = None, '-'
    return {'window': entry.get('window', 'weekly'), 'used_pct': used_w if used_w is not None else '-',
            'reset_at': reset_w, 'used_5h_pct': used_5h if used_5h is not None else '-', 'reset_5h_at': reset_5h,
            'sampled_at': now_dt.isoformat(), 'source': entry.get('source', source)}

def _parse_text(text: str, now=None, source='agy') -> dict[str, dict]:
    out = {}
    for line in text.splitlines():
        low = line.lower()
        name = next((BUCKETS[k] for k in BUCKETS if k in low), None)
        if not name: continue
        w_m, h_m = re.search(rf'(?:weekly|week|7d)\D*{PCT}', low), re.search(rf'(?:5h|5\s*h|five.?hour)\D*{PCT}', low)
        r_w = re.search(r'(?:weekly|week|7d)[^,\n]*?resets?\s+(?:in\s+)?([0-9dhms]+|\S+)', low)
        r_h = re.search(r'(?:5h|5\s*h|five.?hour)[^,\n]*?resets?\s+(?:in\s+)?([0-9dhms]+|\S+)', low)
        out[name] = _normalize_entry({'used_pct': w_m.group(1) if w_m else '-', 'reset_at': r_w.group(1) if r_w else '-',
                                      'used_5h_pct': h_m.group(1) if h_m else '-', 'reset_5h_at': r_h.group(1) if r_h else '-'}, now, source)
    return out

def _parse_agy_groups(groups: list, now=None, source='agy') -> dict[str, dict]:
    out = {}
    for grp in groups:
        if not isinstance(grp, dict): continue
        name = str(grp.get('name', '')).lower()
        targets = (('agy-gemini-pro', 'agy-gemini-flash') if 'gemini' in name
                   else ('agy-3p',) if ('claude' in name or '3p' in name or 'gpt' in name) else ())
        if not targets: continue
        entry = {}
        for b in grp.get('buckets') or ():
            if not isinstance(b, dict) or b.get('remaining_fraction') is None: continue
            used, win = round((1.0 - float(b['remaining_fraction'])) * 100.0, 1), str(b.get('window', '')).lower()
            if win == 'weekly': entry['used_pct'], entry['reset_at'] = used, b.get('reset_time') or '-'
            elif win == '5h': entry['used_5h_pct'], entry['reset_5h_at'] = used, b.get('reset_time') or '-'
        if entry:
            norm = _normalize_entry(entry, now, source)
            for t in targets: out[t] = dict(norm)
    return out

def parse_snapshot(raw, now=None, source='agy') -> dict[str, dict]:
    if isinstance(raw, str):
        try: raw = json.loads(raw)
        except ValueError: return _parse_text(raw, now, source)
    if isinstance(raw, dict):
        groups = ((raw.get('command') or {}).get('data') or {}).get('groups') or raw.get('groups')
        if isinstance(groups, list): return _parse_agy_groups(groups, now, source)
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
    if runner is None and not exe: return {}
    code, out = (runner or _default_run)([exe or 'agy', 'usage', '--json'])
    return parse_snapshot(out, now, source='agy') if code == 0 and out.strip() else {}

def _non_empty(pool_name: str, entry: dict, now, source: str) -> dict[str, dict]:
    norm = _normalize_entry(entry, now, source=source) if entry else None
    return {pool_name: norm} if norm and (norm['used_pct'] != '-' or norm['used_5h_pct'] != '-') else {}

def sample_codex(sessions_dir=None, now=None) -> dict[str, dict]:
    """Read the latest token_count rate_limits from Codex session JSONL logs."""
    root = Path(sessions_dir or '~/.codex/sessions').expanduser()
    if not root.is_dir(): return {}
    best = None
    for path in sorted(root.rglob('*.jsonl')):
        try: mtime, lines = path.stat().st_mtime, path.read_text(encoding='utf-8', errors='replace').splitlines()
        except (OSError, UnicodeError): continue
        for idx, line in enumerate(lines):
            try: obj = json.loads(line) if line.strip() else None
            except ValueError: continue
            p = obj.get('payload') if isinstance(obj, dict) and obj.get('type') == 'event_msg' else None
            limits = p.get('rate_limits') if isinstance(p, dict) and p.get('type') == 'token_count' else None
            if not isinstance(limits, dict) or not any(isinstance(limits.get(k), dict) for k in ('primary', 'secondary')): continue
            try: stamp = pool.utc(obj['timestamp']).timestamp() if obj.get('timestamp') else mtime
            except ValueError: stamp = mtime
            if best is None or (stamp, mtime, idx) > best[0]: best = ((stamp, mtime, idx), limits)
    if not best: return {}
    entry = {}
    for slot, default_win in (('primary', 300), ('secondary', 10080)):
        if isinstance(b := best[1].get(slot), dict) and (win := b.get('window_minutes', default_win)) in (300, 10080):
            p_k, r_k = ('used_5h_pct', 'reset_5h_at') if win == 300 else ('used_pct', 'reset_at')
            entry[p_k], entry[r_k] = b.get('used_percent', b.get('used_pct')), b.get('resets_at', b.get('reset_at'))
    return _non_empty('codex', entry, now, 'codex-session')

def sample_claude_statusline(path=None, now=None) -> dict[str, dict]:
    """Read Claude Code statusLine rate_limits JSON, returning {} when absent."""
    quota_path = Path(path or os.environ.get('WOS_CLAUDE_QUOTA_PATH') or '~/.claude/statusline-quota.json').expanduser()
    try: data = json.loads(quota_path.read_text(encoding='utf-8')) if quota_path.is_file() else None
    except (OSError, ValueError): return {}
    if not isinstance(data, dict): return {}
    limits = data.get('rate_limits') if isinstance(data.get('rate_limits'), dict) else data
    entry = {}
    for keys, p_k, r_k in ((('five_hour', '5h', 'rolling_5h'), 'used_5h_pct', 'reset_5h_at'),
                           (('seven_day', 'weekly', '7d'), 'used_pct', 'reset_at')):
        if isinstance(b := next((limits[k] for k in keys if isinstance(limits.get(k), dict)), None), dict):
            entry[p_k], entry[r_k] = b.get('used_percentage', b.get('used_pct')), b.get('resets_at', b.get('reset_at'))
    return _non_empty('claude-code', entry, now, 'claude-statusline')

def sample_all(pools=None, *, runners=None, now=None, codex_dir=None, claude_path=None) -> dict[str, dict]:
    now = pool.utc(now)
    merged = {n: (_clear_expired(r, now) if n != 'free' else dict(r)) for n, r in (pools or {}).items()}
    merged.setdefault('free', {'window': 'rolling', 'used_pct': '0', 'reset_at': '-', 'used_5h_pct': '-',
                               'reset_5h_at': '-', 'sampled_at': now.date().isoformat(), 'cooldown_until': '-', 'source': 'seed'})
    runners = runners or {}
    samples = {**sample_agy(runners.get('agy'), now), **sample_codex(codex_dir, now=now), **sample_claude_statusline(claude_path, now=now)}
    for harness, run in runners.items():
        if harness != 'agy':
            code, out = run([harness, 'quota', '--json'])
            if code == 0 and out.strip(): samples.update(parse_snapshot(out, now, source=harness))
    for name, row in samples.items():
        prev, keep = merged.get(name, {}), {}
        for u_k, r_k in (('used_pct', 'reset_at'), ('used_5h_pct', 'reset_5h_at')):
            if row[u_k] == '-' and row[r_k] == '-' and u_k in prev:
                keep[u_k], keep[r_k] = prev[u_k], prev.get(r_k, '-')
        merged[name] = {**prev, **row, **keep, 'cooldown_until': prev.get('cooldown_until', '-')}
    return merged

def update_pools(path=pool.STATE / 'pools.tsv', *, runners=None, now=None, codex_dir=None, claude_path=None, log_path=None) -> dict[str, dict]:
    path, now = Path(path), pool.utc(now)
    with pool.locked(path.with_suffix('.lock')):
        updated = sample_all(pool.load_pools(path), runners=runners, now=now, codex_dir=codex_dir, claude_path=claude_path)
        pool.save_pools(updated, path)
    sampled = [{'pool': n, **r} for n, r in sorted(updated.items()) if r.get('sampled_at') == now.isoformat()]
    pool.append_quota_log(sampled, Path(log_path) if log_path is not None else path.parent / 'quota_log.tsv')
    return updated

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='quota'); parser.add_argument('--pools', default=str(pool.STATE / 'pools.tsv'))
    parser.add_argument('--json', action='store_true'); args = parser.parse_args(argv)
    rows = update_pools(Path(args.pools))
    print(json.dumps(rows, indent=2, sort_keys=True) if args.json
          else pool._tsv(pool.POOLS, [{'pool': k, **v} for k, v in sorted(rows.items())]), end='')
    return 0

if __name__ == '__main__': raise SystemExit(main())

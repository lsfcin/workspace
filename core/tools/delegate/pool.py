"""Quota snapshots and the measured inputs to routing and calibration."""
from __future__ import annotations

import csv, io, json, math, os, re, statistics, tempfile
from collections import Counter
import datetime as dt
from contextlib import suppress
from pathlib import Path

from active_workers import locked, process_start_time

STATE = Path(__file__).resolve().parents[2] / 'state'
POOLS = 'pool window used_pct reset_at used_5h_pct reset_5h_at sampled_at cooldown_until source'.split()
QUOTA_LOG = 'sampled_at pool used_pct reset_at used_5h_pct reset_5h_at source'.split()
FIVE_H_LIMIT = 85.0
MAX_ACTIVE = 2 # live workers per pool
RUNS = 'plan_id step_id role route pool expect_s actual_s expect_tok actual_tok status retries critic_verdict ts'.split()
CALIBRATION = 'role route n p50_s p80_s p50_tok p80_tok fail_rate updated_at'.split()

def utc(value=None):
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        value = dt.datetime.combine(value, dt.time())
    value = value or dt.datetime.now(dt.timezone.utc)
    return value.replace(tzinfo=value.tzinfo or dt.timezone.utc).astimezone(dt.timezone.utc)
def read_table(path, *, skip_comments=False):
    lines = path.read_text(encoding='utf-8').splitlines() if path.is_file() else []
    return list(csv.DictReader((line for line in lines if not skip_comments or not line.lstrip().startswith('#')), delimiter='\t'))
def benchmark_warnings(path, today):
    if not path.is_file(): return []
    lines = path.read_text(encoding='utf-8').splitlines()
    headers = [next((line for line in lines if '\t' in line), ''), *(line for line in lines if line.lstrip().startswith('#'))]
    dates = []
    for stamp in re.findall(r'(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)', '\n'.join(headers)):
        with suppress(ValueError): dates.append(dt.date.fromisoformat(stamp))
    updated = max(dates) if dates else dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).date()
    age = (utc(today).date() - updated).days
    return [f'core/benchmarks.txt is {age} days old. Refresh the benchmark data.'] if age > 30 else []
def save_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, encoding='utf-8', mode='w', newline='', delete=False) as stream:
        scratch = Path(stream.name)
        try:
            stream.write(text)
            stream.close()
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)
def _tsv(fields, rows, header=True):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fields, delimiter='\t', lineterminator='\n', restval='-', extrasaction='ignore')
    if header: writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
def append_run(state, row):
    path = state / 'plan_runs.tsv'
    with locked(path.with_suffix('.lock')), path.open('a', encoding='utf-8', newline='') as stream:
        stream.write(_tsv(RUNS, [row], header=stream.tell() == 0))
def append_quota_log(rows, path=STATE / 'quota_log.tsv'):
    """Append sampled pool snapshots to quota_log.tsv, writing the header once."""
    if not rows: return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path.with_suffix('.lock')), path.open('a', encoding='utf-8', newline='') as stream:
        stream.write(_tsv(QUOTA_LOG, rows, header=stream.tell() == 0))
def load_pools(path=STATE / 'pools.tsv') -> dict[str, dict]:
    return {row['pool']: row for row in read_table(Path(path))}
def save_pools(pools, path=STATE / 'pools.tsv'):
    save_text(Path(path), _tsv(POOLS, [{'pool': name, **row} for name, row in sorted(pools.items())]))

def weekly_slack(row, now=None) -> float:
    if row.get('pool') == 'free' or row.get('window') == 'rolling':
        return 0.01
    reset = row.get('reset_at') or '-'
    days = 3.5 if reset == '-' else (utc(reset) - utc(now)).total_seconds() / 86400
    return max(0.0, 100.0 - number(row.get('used_pct'), 0.0)) / min(7.0, max(0.5, days))
def is_cooling(row, now=None) -> bool:
    until = row.get('cooldown_until') or '-'
    return until != '-' and utc(until) > utc(now)
def is_5h_blocked(row, now=None, limit=FIVE_H_LIMIT) -> bool:
    used = number(row.get('used_5h_pct'))
    if used is None or used < limit: return False
    reset = row.get('reset_5h_at') or '-'
    return reset == '-' or utc(reset) > utc(now)

def active_pools(active_dir=STATE / 'active_workers') -> set[str]: # those already at MAX_ACTIVE
    live = Counter()
    for path in Path(active_dir).glob('*.json'):
        try:
            row = json.loads(path.read_text(encoding='utf-8'))
            pid, name = row['pid'], row['pool']
            if type(pid) is not int or pid < 1 or not isinstance(name, str): continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        try:
            os.kill(pid, 0)
            if 'start_time' in row and process_start_time(pid) != row['start_time']:
                continue
        except PermissionError: pass
        except (OSError, OverflowError):
            continue
        live[name] += 1
    return {name for name, n in live.items() if n >= MAX_ACTIVE}
def is_free(row): return row.get('pool') == 'free' or row.get('cost') == 'free'
def rank_candidates(candidates, pools, busy, now=None):
    def priority(row):
        quota = pools.get(row.get('pool'), {})
        return (not is_free(row), row.get('level', 0), -weekly_slack(quota, now), row['worker'])
    return sorted((r for r in candidates if r.get('pool') not in busy
                   and not is_cooling(quota := pools.get(r.get('pool'), {}), now)
                   and not is_5h_blocked(quota, now) and weekly_slack(quota, now) > 0), key=priority)
def record_cooldown(pool, seconds, path=STATE / 'pools.tsv', *, now=None):
    path, now = Path(path), utc(now)
    with locked(path.with_suffix('.lock')):
        pools = load_pools(path)
        row = pools.setdefault(pool, dict(pool=pool, window='rolling' if pool == 'free' else 'weekly', used_pct=0, reset_at='-',
                                          used_5h_pct='-', reset_5h_at='-', sampled_at='-', cooldown_until='-', source='seed'))
        until = now + dt.timedelta(seconds=seconds)
        if not is_cooling(row, until):
            row.update(cooldown_until=until.isoformat())
            save_pools(pools, path)

def worker_calls(state):
    """workers.tsv is headerless. Its legacy minute-resolution timestamps use local time."""
    path = state / 'workers.tsv'
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines() if path.is_file() else ():
        f = line.split('\t')
        if len(f) < 6: continue
        try:
            stamp = dt.datetime.fromisoformat(f[0]).astimezone(dt.timezone.utc)
        except ValueError:
            continue
        rows.append(dict(ts=stamp.isoformat(), minute=len(f[0]) == 16, route=f[1], role=f[3], status=f[4],
                         actual_s=f[5], actual_tok=f[8] if len(f) > 8 else '-'))
    return rows

def number(value, default=None):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return n if math.isfinite(n) and n >= 0 else default
def percentiles(values):
    values = sorted(v for v in values if v is not None)
    return (statistics.median(values), values[math.ceil(.8 * len(values)) - 1]) if values else (None, None)
def pair(row): return row['role'], row['route']

def estimate(key, sources, seconds, tokens):
    values = {}
    for rows in sources:
        matched = [r for r in rows if pair(r) == key and r.get('status', 'ok') == 'ok']
        for unit in ('s', 'tok'):
            observed = percentiles(number(r.get(f'actual_{unit}')) for r in matched)
            for p, sample in zip(('p50', 'p80'), observed):
                field = f'{p}_{unit}'
                measured = next((n for r in matched if (n := number(r.get(field))) is not None), sample)
                if measured is not None: values.setdefault(field, measured)
    return {**dict(p50_s=seconds, p80_s=seconds, p50_tok=tokens, p80_tok=tokens), **values}

def calibrate(state, observed, legacy, now):
    path = state / 'plan_calibration.tsv'
    with locked(path.with_suffix('.lock')):
        existing = {pair(r): r for r in read_table(path)}
        history = read_table(state / 'plan_runs.tsv') + legacy
        for key in sorted({pair(r) for r in observed}):
            samples = [r for r in history if pair(r) == key and r['status'] != 'busy']
            if not samples: continue
            row = dict(role=key[0], route=key[1], n=len(samples), updated_at=utc(now).isoformat(),
                       fail_rate=sum(r['status'] != 'ok' for r in samples) / len(samples))
            for unit in ('s', 'tok'):
                p50, p80 = percentiles(number(r.get(f'actual_{unit}')) for r in samples if r['status'] == 'ok')
                row.update({f'p50_{unit}': p50 if p50 is not None else '-', f'p80_{unit}': p80 if p80 is not None else '-'})
            existing[key] = row
        save_text(path, _tsv(CALIBRATION, [existing[key] for key in sorted(existing)]))

def worker_diff(state, plan, rows, steps):
    """Infer assignments only for calls without structured run records in this plan's window."""
    start, mine = utc(plan['created_at']), plan.get('session_id')
    # Only this session's (or an unstamped) later plan closes the window.
    later = (utc(d['created_at']) for p in (state / 'plans').glob('*.json') if isinstance(d := json.loads(p.read_text(encoding='utf-8')), dict) and d.get('plan_id') and d.get('created_at')
             and (not mine or d.get('session_id') in (None, mine)))
    end = min((t for t in later if t > start), default=dt.datetime.max.replace(tzinfo=dt.timezone.utc))
    remaining = [s for s in steps.values() if s['kind'] == 'worker' and not any(
        r['step_id'] == s['id'] and pair(r) == pair(s) for r in rows)]
    # Calls timed under another plan ID belong to that plan.
    claims = rows + [r for r in read_table(state / 'plan_runs.tsv') if r.get('plan_id') != plan['plan_id']
                     and r.get('status') not in ('busy', 'waived') and number(r.get('actual_s')) is not None]
    dedup = [1 + int(number(r.get('retries'), 0)) for r in claims]
    legacy = []
    for call in worker_calls(state):
        stamp = utc(call['ts'])
        floor = (lambda t: t.replace(second=0, microsecond=0)) if call['minute'] else (lambda t: t)
        if not floor(start) <= stamp < floor(end): continue
        for i, row in enumerate(claims):
            finish = utc(row['ts'])
            begin = finish - dt.timedelta(seconds=number(row.get('actual_s'), 0))
            if dedup[i] and pair(call) == pair(row) and floor(begin) <= stamp <= floor(finish):
                dedup[i] -= 1
                break
        else:
            step = next((s for s in remaining if pair(s) == pair(call)), None)
            if step is not None: remaining.remove(step)
            legacy.append({**call, 'step_id': step['id'] if step else '-', 'expect_s': step['expect_s'] if step else '-'})
    return legacy

# plan_route.py — capability filtering, ranking, escalation, pinning, and base estimates for plan.py.
from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import delegation
import pool
import score
import workers


def routing_inputs(state: Path, root: Path, candidates=None, benchmarks_path=None):
    catalog = workers.catalog() if candidates is None else list(candidates)
    levels = {r['work']: r['level'] for r in pool.read_table(workers.ROOT / 'core/levels.txt', skip_comments=True)}
    path = Path(benchmarks_path) if benchmarks_path is not None else root / 'core/benchmarks.txt'
    metrics = (workers.table(path) or pool.read_table(path, skip_comments=True)) if path.is_file() else []
    eff = {r['worker']: r.get('level') for r in catalog}
    bm = {r['worker']: r for r in metrics if r.get('effort', eff.get(r['worker'])) == eff.get(r['worker']) or r['worker'] not in eff}
    bm.setdefault('sonnet-agy', bm.get('claude-medium', {}))
    calls = pool.worker_calls(state)
    unrel = Counter(c['route'] for c in calls if c['status'] != 'ok') - Counter(c['route'] for c in calls if c['status'] == 'ok')
    return catalog, levels, path, bm, calls, unrel


def recent_stats(calls, now=None) -> dict[str, tuple[int, int]]:
    """(calls, ok) per route for auto-exclusion: quota misses are cooldown's job, and failures expire."""
    since = pool.utc(now) - dt.timedelta(hours=workers.RECENT_HOURS)
    recent = [c for c in calls if c['status'] != 'quota' and pool.utc(c['ts']) >= since]
    total = Counter(c['route'] for c in recent)
    ok = Counter(c['route'] for c in recent if c['status'] == 'ok')
    return {route: (n, ok[route]) for route, n in total.items()}


@dataclass
class RoutingContext:
    ordered: list[dict]
    pools: dict[str, dict]
    busy: set[str]
    penalties: dict[str, int]
    stats: dict[str, tuple[int, int]]
    benchmarks: dict[str, dict]
    unreliable: Counter[str]
    levels: dict[str, str]
    calls: list[dict]
    benchmarks_path: Path


def routing_context(state: Path, root: Path, candidates=None, benchmarks_path=None, *, now: dt.datetime) -> RoutingContext:
    catalog, levels, path, benchmarks, calls, unreliable = routing_inputs(state, root, candidates, benchmarks_path)
    pools = pool.load_pools(state / 'pools.tsv')
    busy = pool.active_pools(state / 'active_workers')
    available = pool.rank_candidates(catalog, pools, busy, now)
    available_names = {row['worker'] for row in available}
    ordered = available + [row for row in catalog if row['worker'] not in available_names]
    return RoutingContext(
        ordered=ordered, pools=pools, busy=busy, penalties=score.penalties(state / 'delegations.tsv'),
        stats=recent_stats(calls, now), benchmarks=benchmarks, unreliable=unreliable,
        levels=levels, calls=calls, benchmarks_path=path,
    )


WEAK_CRITIC = re.compile(r'(?i)too weak|weaker on deep critique|does not judge')
JUDGING = {'advocate', 'opponent', 'mediator', 'critic', 'reviewer', 'verifier'}
EXTREME = re.compile(r'(?i)extreme cost|gpt-6\.2-astra|\bopus\b|^codex$|^claude-high$')
ROLE_AXES = {'coder': 'code', 'critic': 'review', 'gatherer': 'research'}
HEAVY_CAPS = {'vision', 'multi-file', 'long-context'}
HOT_PCT = 80.0


def extreme(row: dict) -> bool:
    """Whether the worker catalog marks this route as extreme cost."""
    return 'EXTREME COST' in row.get('trap', '')


def trusted(row):
    return not pool.is_free(row) and (row.get('external') is False or row.get('harness') == 'ollama')


def _missing_capabilities(step, route):
    required = set(step.get('requires') or ())
    if 'caps' in route and step['role'] == 'coder':
        required.add('code')
        if len(step.get('write_paths', ())) > 1:
            required.add('multi-file')
    caps = {cap.strip() for key in ('caps', 'env') for cap in (route.get(key) or '').split(',')} - {'', '-'}
    if route.get('tools') == 'tools':
        caps.add('tools')
    missing = required - caps
    if step.get('write_paths') and route.get('tools', 'tools') != 'tools':
        missing.add('tools')
    return missing


def _constraint_rejection(step, route):
    if missing := _missing_capabilities(step, route):
        return 'missing:' + ','.join(sorted(missing))
    if step.get('sensitive') and not trusted(route):
        return 'sensitive'
    return ''


def choose_ranked(step, author_vendors, candidates, benchmarks, unreliable, *, parent_worker=None,
                  prefer_medium=False, pools=None, now=None, penalties=None, busy=(), stats=None) -> tuple[dict, str, list[dict], dict[str, str]]:
    role, allow, pools, pen = step['role'], step.get('allow_extreme') is True, pools or {}, penalties or {}
    anchored = role == 'quoter' or step.get('anchored') is True
    specialist = role in ('coder', 'critic')
    judging = role in JUDGING or step.get('work') == 'review'
    axis = step.get('axis') or ROLE_AXES.get(role)
    jobs = {'critic': ('critic', 'critic-fast', 'critic-high'), 'gatherer': ('describe',), 'summarizer': ('describe',), 'quoter': ('describe',)}.get(role, (role,))
    px = {n: p for n, r in benchmarks.items() if (p := pool.number(r.get('cost_usd'))) is not None}
    stats = stats or {}
    pin = step.get('pin') or step.get('worker')

    def hot(row):
        quota = pools.get(row.get('pool'), {})
        return max(pool.number(quota.get(k), 0) for k in ('used_pct', 'used_5h_pct')) >= HOT_PCT

    def broken(worker):
        calls, ok = stats.get(worker, (0, 0))
        return calls >= 3 and ok == 0

    def reliable(worker):
        return worker not in unreliable and not pen.get(worker)

    def rejection(row):
        worker, level = row['worker'], row.get('level')
        quota = pools.get(row.get('pool'), {})
        if why := _constraint_rejection(step, row):
            return why
        if broken(worker):
            return 'broken: 0 ok calls'
        if row.get('depleted', '-') != '-':
            return 'depleted'
        if row.get('pool') in busy:
            return 'pool busy'
        if pool.is_cooling(quota, now):
            return 'pool cooling'
        if pool.is_5h_blocked(quota, now) or pool.weekly_slack(quota, now) <= 0:
            return 'pool quota'
        if (specialist or judging) and (worker in ('terra', 'nemotron-vl', 'luna') or row.get('job') in ('vision', 'batch')):
            return 'specialized route'
        if level == 'low' and (specialist or not (anchored or role in ('gatherer', 'summarizer'))):
            return 'level too low'
        if role == 'critic' and author_vendors and (not row.get('vendor') or row['vendor'] in author_vendors):
            return 'critic needs an independent vendor'
        if judging and WEAK_CRITIC.search(row.get('weakness', '')):
            return 'weak at review'
        if not allow and any(EXTREME.search(row.get(k, '')) for k in ('worker', 'model', 'id', 'trap')):
            return 'extreme cost'
        if not allow and px.get(worker, 0 if pool.is_free(row) else math.inf) > px.get(parent_worker, math.inf):
            return 'cost exceeds parent'
        if prefer_medium and level == 'high' and not reliable(worker):
            return 'escalation requires a reliable route'
        return ''

    catalog = {r['worker']: r for r in candidates}
    if pin:
        if pin not in catalog:
            raise ValueError(f'{step["id"]}: unknown pinned worker {pin!r}')
        if step.get('pin_override') is not True and (why := _constraint_rejection(step, catalog[pin])):
            raise ValueError(f'{step["id"]}: pinned worker {pin!r}: {why}')
        if not allow and extreme(catalog[pin]):
            why = 'extreme cost'
            return {'vendor': catalog[pin].get('vendor', '-')}, f'blocked: pinned worker {pin!r}: {why}', [], {pin: why}
    eligible, rejected = [], {}
    for worker, row in catalog.items():
        if why := rejection(row):
            rejected[worker] = why
        else:
            eligible.append(row)
    if len(eligible) > 1 and any(r['worker'] == parent_worker for r in eligible):
        rejected[parent_worker] = 'parent worker'
    priced_medium = any(r.get('level') == 'medium' and r['worker'] in px and r['worker'] not in rejected for r in eligible)
    if prefer_medium and priced_medium:
        for r in eligible:
            if r.get('level') == 'high' and not pool.is_free(r) and r['worker'] not in px:
                rejected.setdefault(r['worker'], 'escalation price unknown')

    def rank(row):
        worker, level = row['worker'], row.get('level')
        quota, free = pools.get(row.get('pool'), {}), pool.is_free(row)
        medium = prefer_medium and level == 'medium'
        benchmark = pool.number(benchmarks.get(worker, {}).get(axis), -1)
        used, slack = pool.number(quota.get('used_pct')), pool.weekly_slack(quota, now)
        job_fit, price = row.get('job', jobs[0]) in jobs, px.get(worker, math.inf)
        key = (reliable(worker), -pen.get(worker, 0), medium, job_fit, anchored * (2 * (level == 'low') + free), not hot(row),
               benchmark >= 0, (used or 0) < 75, benchmark, slack, -price if prefer_medium else 0, free == (not specialist))
        why = [f'{level or "unknown"} level']
        if worker in unreliable:
            why.append('unreliable call history')
        if penalty := pen.get(worker):
            why.append(f'penalty {penalty}')
        if reliable(worker):
            why.append('reliable')
        if job_fit:
            why.append(f'{role} job match')
        if benchmark >= 0:
            why.append(f'{axis} {benchmark:g}')
        why.append(f'{used:g}% quota used, {slack:.2f}%/day slack' if used is not None else 'quota unmeasured')
        if worker in px:
            why.append(f'${price:g}/task')
        elif free:
            why.append('free')
        return key, ', '.join(why)

    ranked = sorted(((r, rank(r)) for r in eligible if r['worker'] not in rejected and r['worker'] != pin),
                    key=lambda entry: entry[1][0], reverse=True)
    if pin:
        rejected.pop(pin, None)
        ranked.insert(0, (catalog[pin], ((), f'pinned ({step.get("pin_reason") or "user choice"})')))
    if not ranked:
        reasons = list(dict.fromkeys(rejected.values()))
        if not reasons and step.get('requires'):
            reasons.append('missing:' + ','.join(sorted(set(step['requires']))))
        return {}, f'blocked: no eligible route ({"; ".join(reasons) or "empty catalog"})', [], rejected
    top = [dict(worker=r['worker'], pool=r.get('pool', '-'), level=r.get('level', '-'), why=why)
           for r, (_, why) in ranked[:3]]
    chosen, reason = ranked[0][0], top[0]['why']
    if not pin and prefer_medium and chosen.get('level') == 'high':
        reason += ' [ESCALATED medium->high; guard context/turns]'
        if chosen['worker'] == 'neon':
            reason += ' neon 35-40 turn cap'
    return chosen, reason, top, rejected


def base_estimate(step, contract):
    seconds, tokens = {'coder': (180, 45000), 'critic': (60, 20000)}.get(step['role'], (90, 24000))
    reads = len(set(step['read_paths']).union(contract.get('read_paths', ())))
    writes = len(step['write_paths'])
    heavy = len(HEAVY_CAPS.intersection(step.get('requires') or ()))
    seconds += 15 * reads + 30 * writes + 30 * heavy
    tokens += 3000 * reads + 6000 * writes + 8000 * heavy
    budget = pool.number(contract.get('budget_tokens') or step.get('budget_tokens'))
    if budget:
        scale = budget / delegation.DEFAULT_BUDGET_TOKENS
        return max(1, round(seconds * scale)), max(1, round(min(tokens * scale, budget)))
    return seconds, tokens

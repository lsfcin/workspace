"""Manage saved plan state."""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from contextlib import contextmanager, nullcontext, suppress
from csv import writer
from pathlib import Path

import pool
import workers

def save_plan(state, plan):
    path = state / 'plans' / (plan['plan_id'] + '.json')
    pool.save_text(path, json.dumps(plan, indent=2, ensure_ascii=False) + '\n')


SESSION_ENV = workers.SESSION_ENV


def current_session_id():
    return next((value for key in SESSION_ENV if (value := os.environ.get(key))), None)


def load_plan(state, plan_id, session_id=None):
    folder = state / 'plans'
    if plan_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]+', plan_id):
        raise ValueError(f'invalid plan ID: {plan_id}')
    if plan_id is None:
        if session_id is None:
            session_id = current_session_id()
        if not session_id:
            return None
    paths = [folder / (plan_id + '.json')] if plan_id else sorted(folder.glob('*.json'), reverse=True)
    for path in paths:
        with suppress(OSError, ValueError):
            data = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
            if isinstance(data, dict) and data.get('plan_id') and data.get('created_at'):
                if plan_id is None and data.get('session_id') != session_id:
                    continue
                return data


@contextmanager
def locked_plan(state, plan_id, *, dry_run=False):
    if plan_id is None and (latest := load_plan(state, None)) is not None:
        plan_id = latest['plan_id']
    if not plan_id or not re.fullmatch(r'[A-Za-z0-9_-]+', plan_id):
        raise ValueError(f'{plan_id or "latest"}: invalid or missing plan ID')
    with nullcontext() if dry_run else pool.locked(state / 'plans' / (plan_id + '.lock')):
        if (plan := load_plan(state, plan_id)) is None:
            raise ValueError(f'{plan_id}: plan not found')
        yield plan


def runs(state, plan_id):
    return [r for r in pool.read_table(state / 'plan_runs.tsv') if r.get('plan_id') == plan_id and r.get('status') != 'busy']


def current_attempt(step, row):
    if step['id'] != row.get('step_id') or pool.pair(step) != pool.pair(row):
        return False
    if since := step.get('route_since'):
        # The saved route and run log both use ISO timestamps in UTC.
        return bool(row.get('ts')) and row['ts'] >= since
    return True


def completed(rows):
    return {r['step_id'] for r in rows if r.get('status') in ('ok', 'waived')}


def _is_author(step):
    return step.get('role') != 'critic' or bool(step.get('write_paths'))


def author_vendors(step, ancestors):
    vendors = {other.get('vendor') for other in ancestors if _is_author(other)}
    return (vendors | {step.get('author_vendor')}) - {None, '', '-'}


def _ancestors(steps, step):
    pending, seen = list(step['depends_on']), set()
    while pending:
        sid = pending.pop()
        if sid not in seen:
            seen.add(sid)
            parent = steps[sid]
            yield parent
            pending.extend(parent['depends_on'])


def _editable_step(plan, step_id, rows):
    step = next((s for s in plan['steps'] if s['id'] == step_id), None)
    if step is None:
        raise ValueError(f'{step_id}: step not found')
    if step_id in completed(rows):
        raise ValueError(f'{step_id}: step already completed (ok or waived)')
    return step


def _route_details(plan, step, route, *, record_status=None):
    if step.get('kind', 'worker') != 'worker':
        row, vendor = {'pool': 'external' if route == 'manual:human' else '-'}, None
    else:
        import plan_route, spend_gate

        if not route.strip() or route == '-' or any(char in route for char in '\r\n\t'):
            raise ValueError(f'{step["id"]}: provide a valid route')
        catalog = workers.catalog()
        if record_status and route.startswith('manual:'):
            vendor = route.removeprefix('manual:')
            if vendor != 'human' and (vendor in ('', '-') or not any(r.get('vendor') == vendor for r in catalog)):
                raise ValueError(f'{step["id"]}: unknown manual vendor in {route!r}')
            row = {'worker': route, 'vendor': vendor, 'external': True}
        else:
            row = next((r for r in catalog if r.get('worker') == route), None)
            if row is None:
                raise ValueError(f'{step["id"]}: unknown catalog worker {route!r}')
        vendor = row.get('vendor')
        vendor = vendor if vendor != '-' else None
        steps = {s['id']: s for s in plan['steps']}
        authors = author_vendors(step, _ancestors(steps, step))
        check_step = {**step, 'pin': None, 'worker': None}
        if step.get('allow_extreme') is not True and (record_status or spend_gate.live()):
            check_step['allow_extreme'] = True
        candidate = {**row, 'vendor': vendor}
        if route == 'manual:human':
            check_step.update(sensitive=False, requires=())
        if record_status == 'ok':
            candidate['weakness'] = ''  # A completed review can be recorded even if the router would skip it.
        chosen, why, _, rejected = plan_route.choose_ranked(check_step, authors, [candidate], {}, set())
        if not chosen.get('worker'):
            raise ValueError(f'{step["id"]}: {route}: {rejected.get(route, why)}')
        if _is_author(step) and vendor and vendor != step.get('vendor'):
            for critic in steps.values():
                if (critic.get('kind', 'worker') == 'worker' and critic['role'] == 'critic' and critic['route'] != '-'
                        and critic.get('vendor') in (None, '', '-', vendor)
                        and any(parent is step for parent in _ancestors(steps, critic))):
                    raise ValueError(f'{step["id"]}: {route} conflicts with {critic["id"]}: '
                                     'critic needs an independent vendor')
    return dict(
        route=route, pool=row.get('pool') or 'external',
        model=row.get('id', row.get('model', '-')), vendor=vendor or '-',
        planned_route=step.get('planned_route', step['route']),
        planned_pool=step.get('planned_pool', step['pool']),
    )


def blocked_hint(plan, *, state_dir=pool.STATE):
    pins = [(s, pin) for s in plan['steps'] if s.get('kind', 'worker') == 'worker' and s.get('route') == '-'
            and (pin := s.get('pin') or s.get('worker'))]
    if not pins:
        return None
    import plan_route, spend_gate
    plan_id = plan['plan_id']
    done = completed(runs(Path(state_dir), plan_id))
    catalog = {r.get('worker'): r for r in workers.catalog()}
    hints = []
    for step, pin in pins:
        if step['id'] in done or not plan_route.extreme(catalog.get(pin, {})):
            continue
        try:
            _route_details(plan, step, pin)
        except ValueError as error:
            hints.append(f'plan {plan_id} · {error}')
        else:
            args = shlex.join([plan_id, step['id'], pin])
            hints.append(f'{spend_gate.ASK} plan --reroute {args} # run requires CODE with spend-approval on')
    return '\n'.join(hints) or None


def _log(state, plan_id, step, status, ts):
    pool.append_run(state, {
        **{k: step[k] for k in ('role', 'route', 'pool', 'expect_s', 'expect_tok')},
        'plan_id': plan_id, 'step_id': step['id'], 'status': status, 'ts': ts,
        'retries': 0, 'actual_s': 0 if status == 'waived' else '-', 'actual_tok': 0 if status == 'waived' else '-',
    })


def reroute_step(plan_id, step_id, new_route, *, reason='', state_dir=pool.STATE):
    state = Path(state_dir)
    with locked_plan(state, plan_id) as plan:
        step = _editable_step(plan, step_id, runs(state, plan['plan_id']))
        if step.get('kind', 'worker') != 'worker' or new_route == step['route']:
            raise ValueError(f'{step_id}: reroute requires a worker step and a different route')
        fields = _route_details(plan, step, new_route)
        step.update(fields, reason=reason or 'rerouted', route_since=pool.utc().isoformat())
        save_plan(state, plan)
        return plan


def record_step(plan_id, step_id, *, route=None, status='ok', reason='', state_dir=pool.STATE):
    if status not in ('ok', 'fail'):
        raise ValueError('record status must be ok or fail')
    state = Path(state_dir)
    with locked_plan(state, plan_id) as plan:
        rows = runs(state, plan['plan_id'])
        step = _editable_step(plan, step_id, rows)
        route = step['route'] if route is None else route
        if route == step['route'] == '-':
            raise ValueError(f'{step_id}: provide --route to record a blocked step')
        kind = step['kind']
        if kind != 'worker' and route not in (kind, 'manual:human'):
            raise ValueError(f'{step_id}: {kind} step requires route {kind} or manual:human')
        fields = _route_details(plan, step, route, record_status=status) if route != step['route'] else None
        if status == 'ok' and (missing := set(step['depends_on']) - completed(rows)):
            raise ValueError(f'{step_id}: unfinished dependencies: {", ".join(sorted(missing))}')
        ts = pool.utc().isoformat()
        if fields is not None:
            step.update(fields, route_since=ts)
            reason = reason or 'recorded out-of-band execution'
        if reason:
            step['reason'] = reason
        if reason or (kind != 'worker' and step.get('vendor') != '-'):
            if kind != 'worker':
                step['vendor'] = '-'
            save_plan(state, plan)
        _log(state, plan['plan_id'], step, status, ts)
        return plan


def waive_plan(plan_id=None, step_id=None, *, state_dir=pool.STATE):
    state = Path(state_dir)
    if plan_id is None and not current_session_id():
        raise ValueError('waive without a plan ID needs a session ID; pass the plan ID')
    with locked_plan(state, plan_id) as plan:
        done = completed(runs(state, plan['plan_id']))
        steps = plan.get('steps', [])
        targets = [s for s in steps if s['id'] not in done and (step_id in (None, '*') or s['id'] == step_id)]
        if step_id not in (None, '*') and not targets:
            raise ValueError(f'{step_id}: step not found or already done')
        runnable = any(s.get('id') not in done and s.get('kind', 'worker') == 'worker' and s.get('route') != '-'
                       and all(d in done for d in (s.get('depends_on') or ())) for s in steps)
        ts = pool.utc().isoformat()
        for step in targets:
            _log(state, plan['plan_id'], step, 'waived', ts)
            if step['route'] == '-' or not runnable:
                print(f'warning: waived {plan["plan_id"]}/{step["id"]} (route {step["route"]})', file=sys.stderr)
                with suppress(OSError), (state / 'plan_waives.tsv').open('a', encoding='utf-8', newline='\n') as log:
                    writer(log, delimiter='\t', lineterminator='\n').writerow((ts, plan['plan_id'], step['id'], step['route']))
        return [s['id'] for s in targets]

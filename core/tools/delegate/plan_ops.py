"""Validate worker contracts and manage saved plan state."""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager, nullcontext, suppress
from pathlib import Path

from yaml import YAMLError

import contract_check
import delegation
import plan_route
import pool
import workers

SENSITIVE = re.compile(r'(?i)(?:^|[\W_])(?:cnpq|lgpd|cpf|cnpj|pii|segredos?|\.env|confiden\w*|sens[ií]ve\w*|sensitive)(?:$|[\W_])')
EMIT_HELP = 'core/run tools/delegate/ask run --task "..." --write ... --check "..." --emit'


def workspace_path(root, name):
    if not name or Path(name).is_absolute() or not (path := (root / name).resolve()).is_relative_to(root.resolve()):
        raise ValueError(f'path must stay in the workspace: {name}')
    return path


def require_checks(checks, *, label='checks'):
    if not isinstance(checks, list) or not checks or any(not isinstance(cmd, str) or not cmd.strip() for cmd in checks):
        raise ValueError(f'{label}: provide at least one command and no blank entries')


def material(step, root, *, require_contracts=False, works=None):
    mandatory = step.get('kind', 'worker') == 'worker' and bool(step.get('write_paths'))
    validate = mandatory and require_contracts
    source = step.get('contract') or step.get('task', '')
    try:
        path = None
        if validate:
            source = step.get('contract')
            if not isinstance(source, str) or not source.strip():
                raise ValueError('write_paths require a contract')
            if '\n' not in source:
                path = workspace_path(root, source)
                if Path(source).suffix != '.md' or not path.is_file():
                    raise ValueError('contract must be an existing workspace .md file or inline YAML frontmatter')
        elif '\n' not in source and (len(source) < 256 or (mandatory and step.get('contract'))):
            with suppress(ValueError):
                path = workspace_path(root, source)
        is_file = path is not None and path.is_file()
        text = path.read_text(encoding='utf-8') if is_file else source
        try:
            c = delegation.parse(text) if delegation.is_contract(text) else {}
        except AttributeError as error:
            raise ValueError('YAML frontmatter must be a mapping') from error
        if c and (c.get('role') != step['role'] or delegation.outside(c['write_paths'], step['write_paths'])):
            raise ValueError('contract role and write_paths must agree with the plan')
        names = [p for data in (step, c) for key in ('read_paths', 'write_paths', 'examples') for p in data.get(key, ())]
        paths = [workspace_path(root, p) for p in names]
        if validate:
            if c:
                require_checks(c['checks'])
            if works is None:
                works = {r['work'] for r in pool.read_table(workers.ROOT / 'core/levels.txt', skip_comments=True)}
            roles = set(delegation.load_roles(workers.ROOT / 'core/roles'))
            # This is an offline check. The actual runner checks payload eligibility for its route.
            contract_check.check_contract(text, works, roles, root, local=True)
    except (OSError, TypeError, ValueError, YAMLError, delegation.ConfidentialPayload) as error:
        if validate:
            detail = (error.problem or 'invalid YAML frontmatter') if isinstance(error, YAMLError) else str(error)
            raise ValueError(f'{step["id"]}: invalid write contract ({detail}). Generate one with {EMIT_HELP}') from error
        if isinstance(error, ValueError):
            raise ValueError(f'{step["id"]}: {error}') from error
        raise
    return text, c, bool(step.get('sensitive') or c.get('sensitive')
        or any(SENSITIVE.search(str(p)) for p in [*names, *paths, source if is_file else ''])
        or workers.secret_law.scan_text(text, Path('prompt')))


def save_plan(state, plan):
    path = state / 'plans' / (plan['plan_id'] + '.json')
    pool.save_text(path, json.dumps(plan, indent=2, ensure_ascii=False) + '\n')


SESSION_ENV = ('WOS_SESSION_ID', 'WOS_SESSION', 'CLAUDE_CODE_SESSION_ID',
               'CODEX_THREAD_ID', 'CODEX_SESSION_ID', 'CLAUDE_SESSION_ID')


def current_session_id():
    return next((value for key in SESSION_ENV if (value := os.environ.get(key))), None)


def load_plan(state, plan_id, session_id=None):
    folder = state / 'plans'
    if plan_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]+', plan_id):
        raise ValueError(f'invalid plan ID: {plan_id}')
    if plan_id is None and session_id is None:
        session_id = current_session_id()
    paths = [folder / (plan_id + '.json')] if plan_id else sorted(folder.glob('*.json'), reverse=True)
    for path in paths:
        with suppress(OSError, ValueError):
            data = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
            if isinstance(data, dict) and data.get('plan_id') and data.get('created_at'):
                if plan_id is None and session_id and data.get('session_id') != session_id:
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


def author_vendors(step, ancestors):
    return ({step.get('author_vendor')} | {other.get('vendor') for other in ancestors}) - {None, '', '-'}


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


def _route_details(plan, step, route):
    if not route.strip() or route == '-' or any(char in route for char in '\r\n\t'):
        raise ValueError(f'{step["id"]}: provide a valid route')
    row = next((r for r in workers.catalog() if r['worker'] == route),
               {'worker': route, 'external': True})
    vendor = row.get('vendor')
    vendor = vendor if vendor != '-' else None
    if step['kind'] == 'worker':
        steps = {s['id']: s for s in plan['steps']}
        authors = author_vendors(step, _ancestors(steps, step))
        check_step = {**step, 'pin': None, 'worker': None}
        candidate = {**row, 'vendor': vendor}
        chosen, _, _, rejected = plan_route.choose_ranked(check_step, authors, [candidate], {}, set())
        if not chosen:
            raise ValueError(f'{step["id"]}: {route}: {rejected[route]}')
        if vendor and vendor != step.get('vendor'):
            for critic in steps.values():
                if (critic['kind'] == 'worker' and critic['role'] == 'critic' and critic['route'] != '-'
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


def _log(state, plan_id, step, status, ts):
    pool.append_run(state, {
        **{k: step[k] for k in ('role', 'route', 'pool', 'expect_s', 'expect_tok')},
        'plan_id': plan_id, 'step_id': step['id'], 'status': status, 'ts': ts,
        'retries': 0, 'actual_s': 0 if status == 'waived' else '-', 'actual_tok': 0 if status == 'waived' else '-',
    })


def reroute_step(plan_id, step_id, new_route, *, reason='', state_dir=pool.STATE):
    state = Path(state_dir)
    with locked_plan(state, plan_id) as plan:
        rows = runs(state, plan_id)
        step = _editable_step(plan, step_id, rows)
        if step['kind'] != 'worker' or new_route == step['route']:
            raise ValueError(f'{step_id}: reroute requires a worker step and a different route')
        fields = _route_details(plan, step, new_route)
        ts = pool.utc().isoformat()
        if step['route'] != '-' and not any(r['status'] == 'fail' and current_attempt(step, r) for r in rows):
            _log(state, plan_id, step, 'fail', ts)
        step.update(fields, reason=reason or 'rerouted', route_since=ts)
        save_plan(state, plan)
        return plan


def record_step(plan_id, step_id, *, route=None, status='ok', reason='', state_dir=pool.STATE):
    if status not in ('ok', 'fail'):
        raise ValueError('record status must be ok or fail')
    state = Path(state_dir)
    with locked_plan(state, plan_id) as plan:
        step = _editable_step(plan, step_id, runs(state, plan_id))
        ts = pool.utc().isoformat()
        if route is not None and route != step['route']:
            fields = _route_details(plan, step, route)
            step.update(fields, route_since=ts)
            reason = reason or 'recorded out-of-band execution'
        elif step['route'] == '-':
            raise ValueError(f'{step_id}: provide --route to record a blocked step')
        if reason:
            step['reason'] = reason
            save_plan(state, plan)
        _log(state, plan_id, step, status, ts)
        return plan


def waive_plan(plan_id=None, step_id=None, *, state_dir=pool.STATE):
    state = Path(state_dir)
    if plan_id is None and not current_session_id():
        raise ValueError('waive without a plan ID needs a session ID; pass the plan ID')
    with locked_plan(state, plan_id) as plan:
        done = completed(runs(state, plan['plan_id']))
        targets = [s for s in plan['steps'] if s['id'] not in done and (step_id in (None, '*') or s['id'] == step_id)]
        if step_id not in (None, '*') and not targets:
            raise ValueError(f'{step_id}: step not found or already done')
        ts = pool.utc().isoformat()
        for step in targets:
            _log(state, plan['plan_id'], step, 'waived', ts)
        return [s['id'] for s in targets]

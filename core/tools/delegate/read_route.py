# read_route.py — plan-free read-only delegation router for `ask read`.
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

import delegation
import plan
import plan_route
import pool
import workers

READ_ROLES = ('gatherer', 'scout', 'triage', 'critic')
READ_WORKS = ('survey', 'search', 'review')


def build_read_step(task: str, *, role: str = 'gatherer', work: str = 'survey',
                    reads: Sequence[str] = (), root: Path = workers.ROOT) -> dict:
    """Build a read-only `return: answer` step with zero write_paths."""
    if not task.strip():
        raise ValueError('task needs a description')
    spec = plan.task_spec(task, role=role, work=work, reads=list(reads), force_contract=True)
    step = spec['steps'][0]
    step['id'] = 'R1'
    step['kind'] = 'worker'
    step['work'] = work
    step['read_paths'] = list(reads)
    step['write_paths'] = []
    _, _, step['sensitive'] = plan.material(step, root)
    return step


def select_route(step: dict, *, work: str = 'survey', state_dir: Path = pool.STATE,
                 root: Path = workers.ROOT, candidates=None, benchmarks_path=None, now=None):
    """Route a read-only step using live pools, benchmarks, and delegation penalties."""
    state, root, now = Path(state_dir), Path(root), pool.utc(now)
    context = plan_route.routing_context(state, root, candidates, benchmarks_path, now=now)
    return plan_route.choose_ranked(
        step, set(), context.ordered, context.benchmarks, context.unreliable,
        parent_worker=os.environ.get('WOS_PARENT_WORKER'),
        prefer_medium=context.levels.get(work) == 'medium', pools=context.pools, now=now,
        penalties=context.penalties, busy=context.busy, stats=context.stats,
    )


def cli(argv, run_step, roles, works) -> int:
    cmd, *args = argv
    p = argparse.ArgumentParser(prog=f'ask {cmd}')
    p.add_argument('task', help='read-only task description')
    valid_roles = [r for r in READ_ROLES if r in roles] or list(READ_ROLES)
    p.add_argument('--role', default=valid_roles[0], choices=valid_roles)
    p.add_argument('--work', default='survey', choices=READ_WORKS)
    p.add_argument('--read', action='append', default=[], dest='reads', metavar='PATH')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args(args)
    state = Path(os.environ.get('WOS_DELEGATE_STATE', pool.STATE))
    try:
        step = build_read_step(a.task, role=a.role, work=a.work, reads=a.reads, root=workers.ROOT)
        delegation.validate(delegation.parse(step['contract']), works(), set(roles))
        route, reason, top, _ = select_route(step, work=a.work, state_dir=state, root=workers.ROOT)
    except (OSError, ValueError, KeyError) as error:
        p.error(str(error))
    if not route.get('worker'):
        print(reason, file=sys.stderr)
        return 1
    step.update(
        route=route['worker'],
        pool=route.get('pool', '-'),
        model=route.get('id', route.get('model', '-')),
    )
    if a.dry_run:
        alts = ', '.join(r['worker'] for r in top[1:])
        suffix = f' (alts: {alts})' if alts else ''
        print(f'dry-run: {step["id"]} → {step["route"]} ({step["pool"]}, {route.get("level", "-")}) — {reason}{suffix}')
        return 0
    res = run_step(step, workers.ROOT)
    return {'ok': 0, 'busy': workers.BUSY}.get(res.get('status'), 1)

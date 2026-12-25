# plan.py — plan, execute and calibrate delegation from local tables.
from __future__ import annotations
import argparse, hashlib, json, os, runpy, shlex, subprocess, sys, time
from contextlib import suppress
from graphlib import TopologicalSorter; from pathlib import Path
import delegation, plan_ops, plan_render, pool, workers
from contract_check import material, require_checks, workspace_path
from delegation import MAX_WRITE_PATHS
from plan_ops import waive_plan
from plan_route import (  # noqa: F401
    EXTREME, HEAVY_CAPS, ROLE_AXES, WEAK_CRITIC, base_estimate as _base_estimate,
    choose_ranked, recent_stats, routing_context, routing_inputs, trusted,
)
def graph(spec, root):
    steps, deps, anc, writes = {}, {}, {}, {}
    for orig in spec['steps']:
        step = {'kind': 'worker', 'role': '-', 'depends_on': [], 'read_paths': [], 'write_paths': [], **orig}
        sid = step['id']
        if not isinstance(sid, str) or not sid or sid in steps or step['kind'] not in ('worker', 'deterministic', 'human'):
            raise ValueError(f'invalid or duplicate step: {sid}')
        if (step['kind'] == 'worker' and (count := len(step['write_paths'])) > MAX_WRITE_PATHS
                and step.get('allow_multi_write') is not True):
            raise ValueError(f'{sid}: single-responsibility limit: {count} write_paths (max {MAX_WRITE_PATHS}); '
                'split into smaller slices or set allow_multi_write: true')
        steps[sid], deps[sid] = step, set(step['depends_on'])
        writes[sid] = [workspace_path(root, name) for name in step['write_paths']]
    for sid, dep in deps.items():
        if missing := dep - steps.keys():
            raise ValueError(f'{sid}: missing dependencies {", ".join(sorted(missing))}')
    for sid in TopologicalSorter({s: tuple(steps[s]['depends_on']) for s in steps}).static_order():
        anc[sid] = deps[sid].union(*(anc[d] for d in deps[sid]))
        for other in anc:
            if other not in anc[sid] and other != sid and any(
                    a.is_relative_to(b) or b.is_relative_to(a) for a in writes[sid] for b in writes[other]):
                raise ValueError(f'{other} and {sid}: overlapping write_paths')
    return {sid: steps[sid] for sid in anc}, anc
def build_plan(spec, *, state_dir=pool.STATE, root=workers.ROOT, candidates=None, benchmarks_path=None,
               now=None, today=None, require_contracts=False):
    """Build a saved plan. Internal routing callers may supply synthetic write steps."""
    state, root, now = Path(state_dir), Path(root), pool.utc(now)
    steps, anc = graph(spec, root)
    context = routing_context(state, root, candidates, benchmarks_path, now=now)
    levels = context.levels
    src = [pool.read_table(state / name) for name in ('plan_calibration.tsv', 'plan_runs.tsv')] + [context.calls]
    for sid, step in steps.items():
        route, seconds, tokens = {}, 15 if step['kind'] == 'deterministic' else 0, 0
        if step['kind'] == 'worker':
            _, c, step['sensitive'] = material(step, root, require_contracts=require_contracts, works=set(levels))
            if 'budget_tokens' in c:
                step['budget_tokens'] = c['budget_tokens']
            work = next((value for value in (step.get('work'), c.get('work'), spec.get('work'))
                         if value is not None), None)
            if work is not None:
                if not isinstance(work, str) or work not in levels:
                    raise ValueError(f"{sid}: work {work!r} is not in core/levels.txt (valid: {', '.join(sorted(levels))})")
                step['work'] = work
            if c and not step.get('task'):
                step['task'] = c['sections'].get('Context') or c.get('goal') or '-'
            authors = plan_ops.author_vendors(step, (steps[d] for d in anc[sid]))
            route, reason, top, rejected = choose_ranked(
                step, authors, context.ordered, context.benchmarks, context.unreliable,
                parent_worker=spec.get('parent_worker') or os.environ.get('WOS_PARENT_WORKER'),
                prefer_medium=levels.get(work) == 'medium', pools=context.pools, now=now,
                penalties=context.penalties, busy=context.busy, stats=context.stats)
            step.update(reason=reason, candidates=top, rejected=rejected)
            seconds, tokens = _base_estimate(step, c)
        est = pool.estimate((step['role'], route.get('worker', step['kind'])), src, seconds, tokens)
        expect_s = est['p50_s']
        cap_s = max(int(round(est['p80_s'])), int(round(expect_s * 1.5)), expect_s + 60)
        step.update(route=route.get('worker', '-' if step['kind'] == 'worker' else step['kind']), model=route.get('id', route.get('model', '-')),
            pool=route.get('pool', '-'), vendor=route.get('vendor', '-'), expect_s=expect_s, cap_s=cap_s,
            expect_tok=est['p50_tok'] if tokens else 0, cap_tok=est['p80_tok'] if tokens else 0)
    sid = spec.get('session_id') or plan_ops.current_session_id()
    plan = dict(spec, created_at=now.isoformat(), steps=list(steps.values()),
                warnings=pool.benchmark_warnings(context.benchmarks_path, today or now))
    if sid:
        plan['session_id'] = sid
    plan['plan_id'] = f'{now:%Y%m%d-%H%M%S}-' + hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    plan_ops.save_plan(state, plan)
    return plan
def task_spec(task, role='coder', work='draft', skills=(), reads=(), writes=(), checks=(),
        verify='auto', criteria=(), examples=(), sensitive=False, *, force_contract=False):
    if not task.strip():
        raise ValueError('--task needs a description')
    if not isinstance(work, str):
        writes, checks, work, skills = work, skills or checks, 'draft', ()
    skills, reads, writes, checks, criteria, examples = map(list, (skills, reads, writes, checks, criteria, examples))
    if writes:
        require_checks(checks, label='--write requires --check')
    if checks and not writes:
        raise ValueError('--check requires --write')
    goal = task.strip().splitlines()[0][:120]
    step = {'id': 'T1', 'role': role, 'write_paths': writes}
    if force_contract or work != 'draft' or verify != 'auto' or any((skills, reads, writes, criteria, examples, sensitive)):
        step['contract'] = delegation.render_contract({
            'goal': goal, 'work': work, 'role': role, 'return': 'artifact' if writes else 'answer',
            'critic': verify, 'skills': skills, 'read_paths': reads, 'write_paths': writes,
            'checks': checks, 'criteria': criteria, 'examples': examples, 'sensitive': sensitive,
        }, f'## Context\n{task}')
    else:
        step['task'] = task
    return {'goal': goal, 'steps': [step]}
def run_plan(plan_id, step_id=None, *, dry_run=False, state_dir=pool.STATE, root=workers.ROOT, runner=None):
    state, root = Path(state_dir), Path(root)
    with plan_ops.locked_plan(state, plan_id, dry_run=dry_run) as plan:
        plan_id = plan['plan_id']
        rows = plan_ops.runs(state, plan_id)
        done = plan_ops.completed(rows)
        step = next((s for s in plan['steps'] if s['route'] != '-' and s['id'] not in done and set(s['depends_on']) <= done
            and (s['id'] == step_id if step_id else s['kind'] != 'human'
                 and not any(plan_ops.current_attempt(s, r) for r in rows))), None)
        if step is None:
            raise ValueError(f'{step_id or plan_id}: no runnable step with an eligible route')
        if step['kind'] == 'worker' and step.get('write_paths'):
            material(step, root, require_contracts=True)
        if dry_run:
            return {**step, 'plan_id': plan_id, 'status': 'dry-run'}
        start, det = time.monotonic(), {}
        if step['kind'] == 'worker':
            sr = pool.load_pools(state / 'pools.tsv').get(step['pool'], {})
            if pool.is_cooling(sr) or step['pool'] in pool.active_pools(state / 'active_workers'):
                raise ValueError(f'{step["id"]}: pool {step["pool"]} is cooling or busy')
            runner = runner or runpy.run_path(str(Path(__file__).with_name('ask')))['run_step']
            det = runner(step, root)
            if det['status'] == 'quota':
                pool.record_cooldown(step['pool'], 6 * 3600, state / 'pools.tsv')
        elif step['kind'] == 'deterministic':
            argv = step.get('command') or shlex.split(step.get('contract', ''))
            if not argv:
                raise ValueError(f'{step["id"]}: deterministic step needs a command')
            det = dict(status='fail' if subprocess.run(argv, cwd=root, check=False).returncode else 'ok', actual_tok=0)
        row = {**dict.fromkeys(pool.RUNS, '-'), 'status': 'ok', 'retries': 0, 'actual_tok': 0, **det,
            **{k: step[k] for k in ('role', 'route', 'pool', 'expect_s', 'expect_tok')},
            'plan_id': plan_id, 'step_id': step['id'], 'actual_s': round(time.monotonic() - start, 3), 'ts': pool.utc().isoformat()}
        pool.append_run(state, row)
        return {**row, **{key: step[key] for key in ('model', 'budget_tokens') if key in step}}
def diff_plan(plan_id=None, apply_calibration=False, *, state_dir=pool.STATE, now=None, session_id=None):
    state = Path(state_dir)
    if (plan := plan_ops.load_plan(state, plan_id, session_id)) is None: return 'plan-diff: no plans found'
    rows, steps = plan_ops.runs(state, plan['plan_id']), {s['id']: s for s in plan['steps']}
    rows.extend(legacy := pool.worker_diff(state, plan, rows, steps))
    matched = [r for r in rows if r.get('step_id') in steps and plan_ops.current_attempt(steps[r['step_id']], r)]
    skip, unp = steps.keys() - {r['step_id'] for r in matched}, len(rows) - len(matched)
    drift = pool.percentiles(pool.number(r.get('actual_s')) / float(r['expect_s']) for r in rows
        if r.get('status') != 'waived' and pool.number(r.get('actual_s')) is not None and pool.number(r.get('expect_s'), 0) > 0)
    ret, fail = sum(int(pool.number(r.get('retries'), 0)) for r in rows), sum(r.get('status') not in ('ok', 'waived') for r in rows)
    rej = sum((r.get('critic_verdict') or '').lower() in ('fail', 'reject', 'rejected') for r in rows)
    if apply_calibration and rows: pool.calibrate(state, rows, legacy, now)
    summary = ' · '.join([f'planned={len(steps)} executed={len(steps) - len(skip)}',
        f'skipped={len(skip)}' + (f' ({", ".join(sorted(skip))})' if skip else ''), f'unplanned={unp}',
        'ETA drift p50/p80 ' + (' / '.join(f'{x:.2f}×' for x in drift) if drift[0] is not None else '-'),
        f'retries={ret} failures={fail} critic_rejections={rej}'])
    return '\n'.join([summary, '', plan_render.format_plan_diff(plan, matched)])
format_plan = plan_render.format_plan


def _context_band() -> str | None:
    session = plan_ops.current_session_id()
    return plan_render.context_band({}, session, str(Path.cwd())) if session else None


def cli(argv, runner, roles, works):
    cmd, *args = argv
    p = argparse.ArgumentParser(prog=f'ask {cmd}')
    p.add_argument('target', nargs='?' if cmd in ('plan', 'run') else None,
                   help='saved plan ID or spec file' if cmd == 'plan' else 'saved plan ID')
    if cmd == 'run':
        p.add_argument('--task')
        p.add_argument('--role', default='coder', choices=sorted(roles))
        p.add_argument('--work', default='draft')
        for f in ('--skill', '--read', '--write', '--check', '--criteria', '--example'):
            p.add_argument(f, action='append', default=[])
        p.add_argument('--verify', choices=('auto', 'always', 'never'), default='auto')
        p.add_argument('--sensitive', action='store_true')
        p.add_argument('--emit', action='store_true', help='print --task contract and exit')
        p.add_argument('step_id', nargs='?')
        p.add_argument('--dry-run', action='store_true')
        p.add_argument('--waive', action='store_true')
    else:
        actions = p.add_mutually_exclusive_group()
        actions.add_argument('--diff', action='store_true')
        actions.add_argument('--waive', nargs='?', const='*')
        actions.add_argument('--reroute', nargs=3, metavar=('PLAN_ID', 'STEP_ID', 'NEW_ROUTE'))
        actions.add_argument('--record', nargs=2, metavar=('PLAN_ID', 'STEP_ID'))
        p.add_argument('--apply-calibration', action='store_true')
        p.add_argument('--route')
        p.add_argument('--status', choices=('ok', 'fail'))
        p.add_argument('--reason', default='')
    a, state = p.parse_args(args), Path(os.environ.get('WOS_DELEGATE_STATE', pool.STATE))
    try:
        if cmd == 'run' and a.emit and a.task is None:
            p.error('--emit requires --task')
        if cmd == 'run' and a.task is not None:
            if a.target: p.error('--task builds its own plan; drop the plan_id')
            spec = task_spec(a.task, role=a.role, work=a.work, skills=a.skill, reads=a.read, writes=a.write,
                checks=a.check, verify=a.verify, criteria=a.criteria, examples=a.example, sensitive=a.sensitive, force_contract=True)
            c = spec['steps'][0]['contract']
            delegation.validate(delegation.parse(c), works(), set(roles))
            if a.emit:
                sys.stdout.write(c)
                return 0
            a.target = build_plan(spec, state_dir=state, require_contracts=True)['plan_id']
            print(f'plan: {a.target}')
        elif cmd == 'run' and not a.target and not plan_ops.current_session_id():
            p.error('no session ID; pass an explicit plan_id or use --task')
        elif cmd == 'run' and a.verify != 'auto': p.error('--verify requires --task; a saved plan keeps its contract critic')
        if cmd == 'run':
            if a.waive: print('waived: ' + ', '.join(waive_plan(a.target, a.step_id, state_dir=state))); return 0
            run = run_plan(a.target, a.step_id, dry_run=a.dry_run, state_dir=state, runner=runner)
            strip = plan_render.format_run_strip(run['plan_id'], run, context_band=_context_band())
            print(f'{run["status"]}: {strip}')
            return {'ok': 0, 'dry-run': 0, 'busy': workers.BUSY}.get(run['status'], 1)
        if a.record and a.status is None: p.error('--record requires --status ok or fail')
        if (a.status or a.route is not None) and not a.record: p.error('--status and --route require --record')
        if a.reason and not (a.record or a.reroute): p.error('--reason requires --record or --reroute')
        if (a.record or a.reroute) and (a.target or a.apply_calibration):
            p.error('--record and --reroute take their own plan_id')
        if a.reroute:
            print(format_plan(plan_ops.reroute_step(*a.reroute, reason=a.reason, state_dir=state), details=True))
        elif a.record:
            updated = plan_ops.record_step(*a.record, route=a.route, status=a.status, reason=a.reason, state_dir=state)
            print(diff_plan(updated['plan_id'], state_dir=state))
        elif a.waive is not None: print('waived: ' + ', '.join(waive_plan(a.target, None if a.waive == '*' else a.waive, state_dir=state)))
        elif not a.target and not plan_ops.current_session_id():
            p.error('no session ID; pass an explicit plan_id')
        elif a.diff: print(diff_plan(a.target, a.apply_calibration, state_dir=state))
        elif not a.apply_calibration:
            saved = None
            if a.target != '-':
                with suppress(ValueError):
                    saved = plan_ops.load_plan(state, a.target)
            building = saved is None
            if building:
                if a.target is None:
                    p.error('no plans found for this session; pass an explicit plan_id')
                raw = sys.stdin.read() if a.target == '-' else Path(a.target).read_text(encoding='utf-8')
                saved = build_plan(json.loads(raw), state_dir=state, require_contracts=True)
            print(format_plan(saved, details=True))
            if building and (hint := plan_ops.blocked_hint(saved, state_dir=state)):
                print(hint, file=sys.stderr)
                return 1
        else: p.error('provide a plan ID or spec file, or use --diff, --reroute, or --record')
    except (OSError, ValueError, KeyError) as error: p.error(str(error))
    return 0

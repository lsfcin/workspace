# plan.py — plan, execute and calibrate delegation from local tables.
from __future__ import annotations
import argparse, hashlib, json, math, os, re, runpy, shlex, subprocess, sys, time
from collections import Counter; from contextlib import nullcontext, suppress
from graphlib import TopologicalSorter; from pathlib import Path
import delegation, plan_render, pool, score, workers
from delegation import MAX_WRITE_PATHS
SENSITIVE = re.compile(r'(?i)(?:^|[\W_])(?:cnpq|lgpd|cpf|cnpj|pii|segredos?|\.env|confiden\w*|sens[ií]ve\w*|sensitive)(?:$|[\W_])')
WEAK_CRITIC = re.compile(r'(?i)too weak|weaker on deep critique|does not judge')
EXTREME = re.compile(r'(?i)extreme cost|gpt-6\.2-astra|\bopus\b|^codex$|^claude-high$')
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
def workspace_path(root, name):
    if not name or Path(name).is_absolute() or not (path := (root / name).resolve()).is_relative_to(root.resolve()): raise ValueError(f'path must stay in the workspace: {name}')
    return path
def material(step, root):
    prompt = step.get('contract') or step.get('task', '')
    path = None
    with suppress(ValueError):
        path = workspace_path(root, prompt) if '\n' not in prompt and len(prompt) < 256 else None
    text = path.read_text(encoding='utf-8') if (is_file := path is not None and path.is_file()) else prompt
    c = delegation.parse(text) if delegation.is_contract(text) else {}
    if c and (c.get('role') != step['role'] or delegation.outside(c['write_paths'], step['write_paths'])):
        raise ValueError(f'{step["id"]}: contract role and write_paths must agree with the plan')
    names = [p for data in (step, c) for key in ('read_paths', 'write_paths', 'examples') for p in data.get(key, ())]
    paths = [workspace_path(root, p) for p in names]
    return text, c, bool(step.get('sensitive') or c.get('sensitive')
        or any(SENSITIVE.search(str(p)) for p in [*names, *paths, prompt if is_file else ''])
        or workers.secret_law.scan_text(text, Path('prompt')))
def trusted(row): return not pool.is_free(row) and (row.get('external') is False or row.get('harness') == 'ollama')
def choose(step, author_vendors, candidates, benchmarks, unreliable, *, parent_worker=None, prefer_medium=False, pools=None, now=None, penalties=None):
    role, allow, pools, pen = step['role'], step.get('allow_extreme') is True, pools or {}, penalties or {}
    anc = role == 'quoter' or step.get('anchored') is True
    score = {'coder': 'code', 'critic': 'review'}.get(role)
    px = {n: p for n, r in benchmarks.items() if (p := pool.number(r.get('cost_usd'))) is not None}
    pl = lambda r: pools.get(r.get('pool'), {})
    bn = lambda r: pool.number(benchmarks.get(r['worker'], {}).get(score), -1)
    elig = [r for r in candidates if r.get('depleted', '-') == '-'
        and not pool.is_cooling(q := pl(r), now) and not pool.is_5h_blocked(q, now)
        and (not q or pool.weekly_slack(q, now) > 0)
        and (not score or (r['worker'] not in ('terra', 'nemotron-vl', 'luna') and r.get('job') not in ('vision', 'batch')))
        and (r.get('level') != 'low' or (not score and (anc or role in ('gatherer', 'summarizer'))))
        and (not step['sensitive'] or trusted(r))
        and (not step['write_paths'] or r.get('tools', 'tools') == 'tools')
        and (role != 'critic' or not author_vendors or (r.get('vendor') and r['vendor'] not in author_vendors))
        and (role != 'critic' or not WEAK_CRITIC.search(r.get('weakness', '')))
        and (allow or not any(EXTREME.search(r.get(k, '')) for k in ('worker', 'model', 'id', 'trap')))
        and (allow or px.get(r['worker'], 0 if pool.is_free(r) else math.inf) <= px.get(parent_worker, math.inf))]
    elig = [r for r in elig if r['worker'] != parent_worker] or elig
    if prefer_medium and any(r.get('level') == 'medium' and r['worker'] in px for r in elig):
        elig = [r for r in elig if r.get('level') != 'high' or r['worker'] in px]
    jobs = {'critic': ('critic', 'critic-fast', 'critic-high'), 'gatherer': ('describe',), 'summarizer': ('describe',), 'quoter': ('describe',)}.get(role, (role,))
    return max(elig, key=lambda r: (
        r['worker'] not in unreliable and not pen.get(r['worker']), -pen.get(r['worker'], 0),
        prefer_medium and r.get('level') == 'medium', r.get('job', jobs[0]) in jobs, anc * (2 * (r.get('level') == 'low') + pool.is_free(r)),
        bn(r) >= 0 if score else True, pool.number(pl(r).get('used_pct'), 0.0) < 75.0,
        bn(r), pool.weekly_slack(pl(r), now), -px.get(r['worker'], math.inf) if prefer_medium else 0,
        pool.is_free(r) == (score is None)), default={})
def build_plan(spec, *, state_dir=pool.STATE, root=workers.ROOT, candidates=None, benchmarks_path=None, now=None, today=None):
    state, root, now = Path(state_dir), Path(root), pool.utc(now)
    steps, anc = graph(spec, root)
    catalog = workers.catalog() if candidates is None else list(candidates)
    med = {r['work'] for r in pool.read_table(workers.ROOT / 'core/levels.txt', skip_comments=True) if r['level'] == 'medium'}
    path = Path(benchmarks_path) if benchmarks_path is not None else root / 'core/benchmarks.txt'
    metrics = (workers.table(path) or pool.read_table(path, skip_comments=True)) if path.is_file() else []
    eff = {r['worker']: r.get('level') for r in catalog}
    bm = {r['worker']: r for r in metrics if r.get('effort', eff.get(r['worker'])) == eff.get(r['worker']) or r['worker'] not in eff}
    bm.setdefault('sonnet-agy', bm.get('claude-medium', {}))
    calls = pool.worker_calls(state)
    src = [pool.read_table(state / name) for name in ('plan_calibration.tsv', 'plan_runs.tsv')] + [calls]
    unrel = Counter(c['route'] for c in calls if c['status'] != 'ok') - Counter(c['route'] for c in calls if c['status'] == 'ok')
    avail = pool.rank_candidates(catalog, pools := pool.load_pools(state / 'pools.tsv'), pool.active_pools(state / 'active_workers'), now)
    pen = score.penalties(state / 'delegations.tsv')
    for sid, step in steps.items():
        route, seconds, tokens = {}, 15 if step['kind'] == 'deterministic' else 0, 0
        if step['kind'] == 'worker':
            _, c, step['sensitive'] = material(step, root)
            authors = {steps[d].get('vendor') for d in anc[sid]} | {step.get('author_vendor')}
            route = choose(step, authors - {None, '', '-'}, avail, bm, unrel, parent_worker=spec.get('parent_worker') or os.environ.get('WOS_PARENT_WORKER'),
                prefer_medium=(step.get('work') or c.get('work') or spec.get('work')) in med, pools=pools, now=now, penalties=pen)
            seconds, tokens = (60, 20000) if step['role'] == 'critic' else (180, 45000)
        est = pool.estimate((step['role'], route.get('worker', step['kind'])), src, seconds, tokens)
        expect_s = est['p50_s']
        cap_s = max(int(round(est['p80_s'])), int(round(expect_s * 1.5)), expect_s + 60)
        step.update(route=route.get('worker', '-' if step['kind'] == 'worker' else step['kind']), model=route.get('id', route.get('model', '-')),
            pool=route.get('pool', '-'), vendor=route.get('vendor', '-'), expect_s=expect_s, cap_s=cap_s,
            expect_tok=est['p50_tok'] if tokens else 0, cap_tok=est['p80_tok'] if tokens else 0)
    plan = dict(spec, created_at=now.isoformat(), steps=list(steps.values()), warnings=pool.benchmark_warnings(path, today or now))
    plan['plan_id'] = f'{now:%Y%m%d-%H%M%S}-' + hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    pool.save_text(state / 'plans' / (plan['plan_id'] + '.json'), json.dumps(plan, indent=2, ensure_ascii=False) + '\n')
    return plan
def task_spec(task, role='coder', work='draft', skills=(), reads=(), writes=(), checks=(),
        verify='auto', criteria=(), examples=(), sensitive=False, *, force_contract=False):
    if not task.strip():
        raise ValueError('--task needs a description')
    if not isinstance(work, str):
        writes, checks, work, skills = work, skills or checks, 'draft', ()
    skills, reads, writes, checks, criteria, examples = map(list, (skills, reads, writes, checks, criteria, examples))
    if writes and not checks:
        raise ValueError('--write makes an artifact: add --check "<command>" so the result is held to something')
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
def _load(state, plan_id):
    folder = state / 'plans'
    if plan_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]+', plan_id):
        raise ValueError(f'invalid plan ID: {plan_id}')
    paths = [folder / (plan_id + '.json')] if plan_id else sorted(folder.glob('*.json'), reverse=True)
    for path in paths:
        with suppress(OSError, ValueError):
            data = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
            if isinstance(data, dict) and data.get('plan_id') and data.get('created_at'): return data
def _runs(state, plan_id):
    return [r for r in pool.read_table(state / 'plan_runs.tsv') if r.get('plan_id') == plan_id and r.get('status') != 'busy']
def run_plan(plan_id, step_id=None, *, dry_run=False, state_dir=pool.STATE, root=workers.ROOT, runner=None):
    state, root = Path(state_dir), Path(root)
    if (plan := _load(state, plan_id)) is None: raise ValueError(f'{plan_id}: plan not found')
    with nullcontext() if dry_run else pool.locked(state / 'plans' / (plan_id + '.lock')):
        rows = _runs(state, plan_id)
        done = {r['step_id'] for r in rows if r.get('status') in ('ok', 'waived')}
        tried = {r['step_id'] for r in rows}
        step = next((s for s in plan['steps'] if s['route'] != '-' and s['id'] not in done and set(s['depends_on']) <= done
            and (s['id'] == step_id if step_id else s['id'] not in tried and s['kind'] != 'human')), None)
        if step is None:
            raise ValueError(f'{step_id or plan_id}: no runnable step with an eligible route')
        if dry_run:
            return {**step, 'status': 'dry-run'}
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
        return row
def waive_plan(plan_id=None, step_id=None, *, state_dir=pool.STATE):
    state = Path(state_dir)
    if (plan := _load(state, plan_id)) is None: raise ValueError(f'{plan_id or "latest"}: plan not found')
    done = {r['step_id'] for r in _runs(state, plan['plan_id']) if r.get('status') in ('ok', 'waived')}
    tgts = [s for s in plan['steps'] if s['id'] not in done and (step_id in (None, '*') or s['id'] == step_id)]
    if step_id not in (None, '*') and not tgts: raise ValueError(f'{step_id}: step not found or already done')
    ts = pool.utc().isoformat()
    for s in tgts:
        pool.append_run(state, {**dict.fromkeys(pool.RUNS, '-'), **{k: s[k] for k in ('role', 'route', 'pool', 'expect_s', 'expect_tok')},
            'plan_id': plan['plan_id'], 'step_id': s['id'], 'actual_s': 0, 'actual_tok': 0, 'status': 'waived', 'retries': 0, 'ts': ts})
    return [s['id'] for s in tgts]
def diff_plan(plan_id=None, apply_calibration=False, *, state_dir=pool.STATE, now=None):
    state = Path(state_dir)
    if (plan := _load(state, plan_id)) is None: return 'plan-diff: no plans found'
    rows, steps = _runs(state, plan['plan_id']), {s['id']: s for s in plan['steps']}
    rows.extend(legacy := pool.worker_diff(state, plan, rows, steps))
    hit = [r['step_id'] for r in rows if r.get('step_id') in steps and pool.pair(r) == pool.pair(steps[r['step_id']])]
    skip, unp = steps.keys() - set(hit), len(rows) - len(hit)
    drift = pool.percentiles(pool.number(r.get('actual_s')) / float(r['expect_s']) for r in rows
        if r.get('status') != 'waived' and pool.number(r.get('actual_s')) is not None and pool.number(r.get('expect_s'), 0) > 0)
    ret, fail = sum(int(pool.number(r.get('retries'), 0)) for r in rows), sum(r.get('status') not in ('ok', 'waived') for r in rows)
    rej = sum((r.get('critic_verdict') or '').lower() in ('fail', 'reject', 'rejected') for r in rows)
    if apply_calibration and rows: pool.calibrate(state, rows, legacy, now)
    return '\n'.join([f'[OK] planned={len(steps)} executed={len(steps) - len(skip)}', f'[SKIPPED] skipped={len(skip)}' + (f' ({", ".join(sorted(skip))})' if skip else ''),
        f'[UNPLANNED] unplanned={unp}', '[CALIBRATE] ETA drift p50/p80 ' + (' / '.join(f'{x:.2f}×' for x in drift) if drift[0] is not None else '-'),
        f'[DEMOTE] retries={ret} failures={fail} critic_rejections={rej}'])
format_plan = plan_render.format_plan
def cli(argv, runner, roles, works):
    cmd, *args = argv
    p = argparse.ArgumentParser(prog=f'ask {cmd}')
    p.add_argument('target', nargs='?' if cmd in ('plan', 'run') else None)
    if cmd == 'run':
        p.add_argument('--task')
        p.add_argument('--role', default='coder', choices=sorted(roles))
        p.add_argument('--work', default='draft')
        for f in ('--skill', '--read', '--write', '--check', '--criteria', '--example'):
            p.add_argument(f, action='append', default=[])
        p.add_argument('--verify', choices=('auto', 'always', 'never'), default='auto')
        p.add_argument('--sensitive', action='store_true')
        p.add_argument('--emit', action='store_true', help='print --task contract and exit')
    for f, kw in (('--diff', dict(action='store_true')), ('--apply-calibration', dict(action='store_true')), ('--waive', dict(nargs='?', const='*'))) if cmd == 'plan' else (
            ('step_id', dict(nargs='?')), ('--dry-run', dict(action='store_true')), ('--waive', dict(action='store_true'))):
        p.add_argument(f, **kw)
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
            a.target = build_plan(spec, state_dir=state)['plan_id']
            print(f'plan: {a.target}')
        elif cmd == 'run' and not a.target: p.error('provide a plan_id or --task')
        if cmd == 'run':
            if a.waive: print('waived: ' + ', '.join(waive_plan(a.target, a.step_id, state_dir=state))); return 0
            run = run_plan(a.target, a.step_id, dry_run=a.dry_run, state_dir=state, runner=runner)
            print(f'{run["status"]}: {run.get("step_id", run.get("id"))} → {run["route"]}')
            return {'ok': 0, 'dry-run': 0, 'busy': workers.BUSY}.get(run['status'], 1)
        if a.waive is not None: print('waived: ' + ', '.join(waive_plan(a.target, None if a.waive == '*' else a.waive, state_dir=state)))
        elif a.diff: print(diff_plan(a.target, a.apply_calibration, state_dir=state))
        elif a.target and not a.apply_calibration:
            raw = sys.stdin.read() if a.target == '-' else Path(a.target).read_text(encoding='utf-8')
            print(format_plan(build_plan(json.loads(raw), state_dir=state)))
        else: p.error('provide a spec file or use --diff [plan_id]')
    except (OSError, ValueError, KeyError) as error: p.error(str(error))
    return 0

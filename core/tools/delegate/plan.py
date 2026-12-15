"""Plan, execute and calibrate delegation from local tables."""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, runpy, shlex, subprocess, time
from collections import Counter
from contextlib import nullcontext, suppress
from graphlib import TopologicalSorter
from pathlib import Path
import delegation, pool, workers
SENSITIVE = re.compile(r'(?i)(?:^|[\W_])(?:cnpq|lgpd|cpf|cnpj|pii|segredos?|\.env|confiden\w*|sens[ií]ve\w*|sensitive)(?:$|[\W_])')
EXTREME = re.compile(r'(?i)extreme cost|gpt-6\.2-astra|\bopus\b|^codex$|^claude-high$')
def graph(spec, root):
    """Return steps in topological order and the ancestors of each step."""
    steps, deps, ancestors, writes = {}, {}, {}, {}
    for original in spec['steps']:
        step = {'kind': 'worker', 'role': '-', 'depends_on': [], 'read_paths': [], 'write_paths': [], **original}
        sid = step['id']
        if not isinstance(sid, str) or not sid or sid in steps or step['kind'] not in ('worker', 'deterministic', 'human'):
            raise ValueError(f'invalid or duplicate step: {sid}')
        steps[sid], deps[sid] = step, set(step['depends_on'])
        writes[sid] = [workspace_path(root, name) for name in step['write_paths']]
    for sid, depends_on in deps.items():
        if missing := depends_on - steps.keys():
            raise ValueError(f'{sid}: missing dependencies {", ".join(sorted(missing))}')
    for sid in TopologicalSorter({s: tuple(steps[s]['depends_on']) for s in steps}).static_order():
        ancestors[sid] = deps[sid].union(*(ancestors[d] for d in deps[sid]))
        for other in ancestors:
            if other not in ancestors[sid] and other != sid and any(
                    a.is_relative_to(b) or b.is_relative_to(a) for a in writes[sid] for b in writes[other]):
                raise ValueError(f'{other} and {sid}: overlapping write_paths')
    return {sid: steps[sid] for sid in ancestors}, ancestors
def workspace_path(root, name):
    if not name or Path(name).is_absolute() or not (path := (root / name).resolve()).is_relative_to(root.resolve()):
        raise ValueError(f'path must stay in the workspace: {name}')
    return path
def material(step, root):
    prompt = step.get('contract') or step.get('task', '')
    path = None
    with suppress(ValueError):
        path = workspace_path(root, prompt) if '\n' not in prompt and len(prompt) < 256 else None
    text = path.read_text(encoding='utf-8') if (is_file := path is not None and path.is_file()) else prompt
    contract = delegation.parse(text) if delegation.is_contract(text) else {}
    if contract and (contract.get('role') != step['role'] or delegation.outside(contract['write_paths'], step['write_paths'])):
        raise ValueError(f'{step["id"]}: contract role and write_paths must agree with the plan')
    names = [p for data in (step, contract) for key in ('read_paths', 'write_paths') for p in data.get(key, ())]
    paths = [workspace_path(root, p) for p in names]
    return text, contract, bool(step.get('sensitive') or contract.get('sensitive')
                                or any(SENSITIVE.search(str(p)) for p in [*names, *paths, prompt if is_file else ''])
                                or workers.secret_law.scan_text(text, Path('prompt')))
def trusted(row):
    return not pool.is_free(row) and (row.get('external') is False or row.get('harness') == 'ollama')
def choose(step, author_vendors, candidates, benchmarks, unreliable, *, parent_worker=None, prefer_medium=False, pools=None, now=None):
    role, allow, pools = step['role'], step.get('allow_extreme') is True, pools or {}
    score = {'coder': 'code', 'critic': 'review'}.get(role)
    prices = {name: price for name, row in benchmarks.items() if (price := pool.number(row.get('cost_usd'))) is not None}
    eligible = [r for r in candidates if r.get('depleted', '-') == '-'
                and not pool.is_cooling(q := pools.get(r.get('pool'), {}), now) and not pool.is_5h_blocked(q, now)
                and (not q or pool.weekly_slack(q, now) > 0)
                and (not score or (r['worker'] not in ('terra', 'nemotron-vl', 'luna') and r.get('job') not in ('vision', 'batch')))
                and (not step['sensitive'] or trusted(r))
                and (not step['write_paths'] or r.get('tools', 'tools') == 'tools')
                and (role != 'critic' or not author_vendors or (r.get('vendor') and r['vendor'] not in author_vendors))
                and (allow or not any(EXTREME.search(r.get(k, '')) for k in ('worker', 'model', 'id', 'trap')))
                and (allow or prices.get(r['worker'], 0 if pool.is_free(r) else math.inf) <= prices.get(parent_worker, math.inf))]
    eligible = [r for r in eligible if r['worker'] != parent_worker] or eligible
    if prefer_medium and any(r.get('level') == 'medium' and r['worker'] in prices for r in eligible):
        eligible = [r for r in eligible if r.get('level') != 'high' or r['worker'] in prices]
    jobs = {'critic': ('critic', 'critic-fast', 'critic-high'), 'gatherer': ('describe',), 'summarizer': ('describe',)}.get(role, (role,))
    return max(eligible, key=lambda r: (
        r['worker'] not in unreliable, prefer_medium and r.get('level') == 'medium',
        r.get('job', jobs[0]) in jobs,
        pool.number(benchmarks.get(r['worker'], {}).get(score), -1) >= 0 if score else True,
        pool.number(pools.get(r.get('pool'), {}).get('used_pct'), 0.0) < 75.0,
        pool.number(benchmarks.get(r['worker'], {}).get(score), -1),
        pool.weekly_slack(pools.get(r.get('pool'), {}), now),
        -prices.get(r['worker'], math.inf) if prefer_medium else 0,
        pool.is_free(r) == (score is None)), default={})
def build_plan(spec, *, state_dir=pool.STATE, root=workers.ROOT, candidates=None, benchmarks_path=None, now=None, today=None):
    state, root, now = Path(state_dir), Path(root), pool.utc(now)
    steps, ancestors = graph(spec, root)
    catalog = workers.catalog() if candidates is None else list(candidates)
    medium_work = {r['work'] for r in pool.read_table(workers.ROOT / 'core/levels.txt', skip_comments=True) if r['level'] == 'medium'}
    path = Path(benchmarks_path) if benchmarks_path is not None else root / 'core/benchmarks.txt'
    metrics = (workers.table(path) or pool.read_table(path, skip_comments=True)) if path.is_file() else []
    efforts = {r['worker']: r.get('level') for r in catalog}
    benchmarks = {r['worker']: r for r in metrics if r.get('effort', efforts.get(r['worker'])) == efforts.get(r['worker'])
                  or r['worker'] not in efforts}
    benchmarks.setdefault('sonnet-agy', benchmarks.get('claude-medium', {}))
    calls = pool.worker_calls(state)
    sources = [pool.read_table(state / name) for name in ('plan_calibration.tsv', 'plan_runs.tsv')] + [calls]
    unreliable = (Counter(call['route'] for call in calls if call['status'] != 'ok')
                  - Counter(call['route'] for call in calls if call['status'] == 'ok'))
    available = pool.rank_candidates(catalog, pools := pool.load_pools(state / 'pools.tsv'), pool.active_pools(state / 'active_workers'), now)
    for sid, step in steps.items():
        route, seconds, tokens = {}, 15 if step['kind'] == 'deterministic' else 0, 0
        if step['kind'] == 'worker':
            _, contract, step['sensitive'] = material(step, root)
            authors = {steps[d].get('vendor') for d in ancestors[sid]} | {step.get('author_vendor')}
            route = choose(step, authors - {None, '', '-'}, available, benchmarks, unreliable, parent_worker=spec.get('parent_worker') or os.environ.get('WOS_PARENT_WORKER'),
                           prefer_medium=(step.get('work') or contract.get('work') or spec.get('work')) in medium_work, pools=pools, now=now)
            seconds, tokens = (60, 20000) if step['role'] == 'critic' else (180, 45000)
        estimates = pool.estimate((step['role'], route.get('worker', step['kind'])), sources, seconds, tokens)
        expect_s = estimates['p50_s']
        cap_s = max(int(round(estimates['p80_s'])), int(round(expect_s * 1.5)), expect_s + 60)
        step.update(route=route.get('worker', '-' if step['kind'] == 'worker' else step['kind']), model=route.get('id', route.get('model', '-')),
                    pool=route.get('pool', '-'), vendor=route.get('vendor', '-'), expect_s=expect_s, cap_s=cap_s,
                    expect_tok=estimates['p50_tok'] if tokens else 0, cap_tok=estimates['p80_tok'] if tokens else 0)
    plan = dict(spec, created_at=now.isoformat(), steps=list(steps.values()), warnings=pool.benchmark_warnings(path, today or now))
    plan['plan_id'] = f'{now:%Y%m%d-%H%M%S}-' + hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    pool.save_text(state / 'plans' / (plan['plan_id'] + '.json'), json.dumps(plan, indent=2, ensure_ascii=False) + '\n')
    return plan
def _load(state, plan_id):
    folder = state / 'plans'
    if plan_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]+', plan_id):
        raise ValueError(f'invalid plan ID: {plan_id}')
    path = folder / (plan_id + '.json') if plan_id else max(folder.glob('*.json'), default=None)
    return json.loads(path.read_text(encoding='utf-8')) if path else None
def run_plan(plan_id, step_id=None, *, dry_run=False, state_dir=pool.STATE, root=workers.ROOT, runner=None):
    state, root = Path(state_dir), Path(root)
    plan = _load(state, plan_id)
    with nullcontext() if dry_run else pool.locked(state / 'plans' / (plan_id + '.lock')):
        rows = [r for r in pool.read_table(state / 'plan_runs.tsv') if r['plan_id'] == plan_id and r['status'] != 'busy']
        done = {r['step_id'] for r in rows if r['status'] == 'ok'}
        tried = {r['step_id'] for r in rows}
        step = next((s for s in plan['steps'] if s['route'] != '-' and s['id'] not in done and set(s['depends_on']) <= done
                     and (s['id'] == step_id if step_id else s['id'] not in tried and s['kind'] != 'human')), None)
        if step is None:
            raise ValueError(f'{step_id or plan_id}: no runnable step with an eligible route')
        if dry_run:
            return {**step, 'status': 'dry-run'}
        start, details = time.monotonic(), {}
        if step['kind'] == 'worker':
            state_row = pool.load_pools(state / 'pools.tsv').get(step['pool'], {})
            if pool.is_cooling(state_row) or step['pool'] in pool.active_pools(state / 'active_workers'):
                raise ValueError(f'{step["id"]}: pool {step["pool"]} is cooling or busy')
            runner = runner or runpy.run_path(str(Path(__file__).with_name('ask')))['run_step']
            details = runner(step, root)
            if details['status'] == 'quota':
                pool.record_cooldown(step['pool'], 6 * 3600, state / 'pools.tsv')
        elif step['kind'] == 'deterministic':
            argv = step.get('command') or shlex.split(step.get('contract', ''))
            if not argv:
                raise ValueError(f'{step["id"]}: deterministic step needs a command')
            details = dict(status='fail' if subprocess.run(argv, cwd=root, check=False).returncode else 'ok', actual_tok=0)
        row = {**dict.fromkeys(pool.RUNS, '-'), 'status': 'ok', 'retries': 0, 'actual_tok': 0, **details,
               **{k: step[k] for k in ('role', 'route', 'pool', 'expect_s', 'expect_tok')},
               'plan_id': plan_id, 'step_id': step['id'],
               'actual_s': round(time.monotonic() - start, 3), 'ts': pool.utc().isoformat()}
        pool.append_run(state, row)
        return row
def diff_plan(plan_id=None, apply_calibration=False, *, state_dir=pool.STATE, now=None):
    state = Path(state_dir)
    if (plan := _load(state, plan_id)) is None:
        return 'plan-diff: no plans found'
    rows = [r for r in pool.read_table(state / 'plan_runs.tsv') if r['plan_id'] == plan['plan_id'] and r['status'] != 'busy']
    steps = {s['id']: s for s in plan['steps']}
    rows.extend(legacy := pool.worker_diff(state, plan, rows, steps))
    matches = [r['step_id'] for r in rows if r['step_id'] in steps and pool.pair(r) == pool.pair(steps[r['step_id']])]
    skipped, unplanned = steps.keys() - set(matches), len(rows) - len(matches)
    drift = pool.percentiles(pool.number(r['actual_s']) / float(r['expect_s']) for r in rows
                             if pool.number(r.get('actual_s')) is not None and pool.number(r.get('expect_s'), 0) > 0)
    retries = sum(int(pool.number(r.get('retries'), 0)) for r in rows)
    failures = sum(r['status'] != 'ok' for r in rows)
    rejections = sum(r.get('critic_verdict', '').lower() in ('fail', 'reject', 'rejected') for r in rows)
    if apply_calibration and rows:
        pool.calibrate(state, rows, legacy, now)
    return '\n'.join([f'[OK] planned={len(steps)} executed={len(steps) - len(skipped)}',
                     f'[SKIPPED] skipped={len(skipped)}' + (f' ({", ".join(sorted(skipped))})' if skipped else ''),
                     f'[UNPLANNED] unplanned={unplanned}',
                     '[CALIBRATE] ETA drift p50/p80 ' + (' / '.join(f'{x:.2f}×' for x in drift) if drift[0] is not None else '-'),
                     f'[DEMOTE] retries={retries} failures={failures} critic_rejections={rejections}'])
def format_plan(plan):
    header = ['Plan ' + plan['plan_id'], '| ID / Task | Role | Contract | Route (Pool) | ~Tok | ETA / Cap |', '|---|---|---|---|---:|---:|']
    def cell(value):
        text = ' '.join(str(value).split())
        return (text if len(text) <= 90 else text[:89] + '…').replace('|', '&#124;')
    for s in plan['steps']:
        route = f'{s["route"]} ({s["pool"]})' if s['route'] != '-' else 'blocked'
        fields = [f'{s["id"]} / {s.get("task", "-")}', s['role'], s.get('contract', '-'), route,
                  f'{s["expect_tok"]:g}', f'{s["expect_s"]:g}s / {s["cap_s"]:g}s']
        header.append('| ' + ' | '.join(map(cell, fields)) + ' |')
    return '\n'.join(header + [f'\nWarning: {warning}' for warning in plan.get('warnings', ())])
def cli(argv, runner):
    command, *args = argv
    parser = argparse.ArgumentParser(prog=f'ask {command}')
    parser.add_argument('target', nargs='?' if command == 'plan' else None)
    if command == 'plan':
        parser.add_argument('--diff', action='store_true')
        parser.add_argument('--apply-calibration', action='store_true')
    else:
        parser.add_argument('step_id', nargs='?')
        parser.add_argument('--dry-run', action='store_true')
    a = parser.parse_args(args)
    state = Path(os.environ.get('WOS_DELEGATE_STATE', pool.STATE))
    try:
        if command == 'run':
            run = run_plan(a.target, a.step_id, dry_run=a.dry_run, state_dir=state, runner=runner)
            print(f'{run["status"]}: {run.get("step_id", run.get("id"))} → {run["route"]}')
            return {'ok': 0, 'dry-run': 0, 'busy': workers.BUSY}.get(run['status'], 1)
        if a.diff:
            print(diff_plan(a.target, a.apply_calibration, state_dir=state))
        elif a.target and not a.apply_calibration:
            print(format_plan(build_plan(json.loads(Path(a.target).read_text(encoding='utf-8')), state_dir=state)))
        else:
            parser.error('provide a spec file or use --diff [plan_id]')
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    return 0

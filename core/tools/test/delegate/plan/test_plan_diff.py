# Deterministic orchestration and quota pacing, with all state under tmp_path.
import json
import os
import subprocess
import sys
from contextlib import contextmanager

import pytest

import plan
import plan_ops
import pool
import workers
from conftest import WORKSPACE_ROOT
from test_delegation import _tool
from test_plan_pool import make_plan, route, step


def logged(p, sid, route_name, seconds, tokens, **extra):
    return {'plan_id': p['plan_id'], 'step_id': sid, 'role': 'coder', 'route': route_name, 'pool': 'paid',
            'expect_s': 180, 'actual_s': seconds, 'expect_tok': 45000, 'actual_tok': tokens,
            'status': 'ok', 'retries': 0, 'critic_verdict': '-', 'ts': '2026-12-15T12:02:00+00:00', **extra}


def test_run_uses_planned_role_and_records_real_usage(tmp_path, monkeypatch, capsys):
    candidates = [route('sol', 'codex', 'openai', id='model')]
    monkeypatch.setattr(workers, 'catalog', lambda: candidates)
    monkeypatch.setattr(workers, 'busy_pools', lambda: set())
    tool = _tool()
    def caller(name, text, role):
        assert (name, role) == ('sol', 'coder')
        assert text.startswith(tool.ROLES['coder'] + '\n\n') and os.environ['WOS_SANDBOX'] == '1'
        return workers.Result(name, 'model', 'ok', 'done', 0.05, 321)
    monkeypatch.setattr(workers, 'call', caller)
    p = make_plan(tmp_path, candidates, step('A'), step('B', depends_on=['A']))
    with pytest.raises(ValueError, match='no runnable'):
        plan.run_plan(p['plan_id'], 'B', state_dir=tmp_path, dry_run=True)
    actual = plan.run_plan(p['plan_id'], state_dir=tmp_path, root=tmp_path, runner=tool.run_step)
    assert (actual['status'], actual['route'], actual['actual_tok']) == ('ok', 'sol', 321)
    assert 'done' in capsys.readouterr().out
    assert pool.read_table(tmp_path / 'plan_runs.tsv')[0]['actual_tok'] == '321'
    assert plan.run_plan(p['plan_id'], state_dir=tmp_path, dry_run=True)['id'] == 'B'


def test_cli_smoke(tmp_path):
    # WOS_SESSION_ID: plan --diff and bare `plan` resolve the current session's plans since
    # 2026-12-22 (d9154b40); without a session they refuse, which the hardening test holds.
    env = {**os.environ, 'WOS_DELEGATE_STATE': str(tmp_path / 'state'), 'WOS_SESSION_ID': 'smoke'}
    def ask(*args):
        return subprocess.check_output([WORKSPACE_ROOT / 'core/run', 'tools/delegate/ask', *args],
                                       cwd=WORKSPACE_ROOT, env=env, encoding='utf-8')
    assert ask('plan', '--diff').strip() == 'plan-diff: no plans found'
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'goal': 'smoke', 'steps': [step('A', kind='deterministic')]}), encoding='utf-8', newline='\n')
    table = ask('plan', str(spec))
    plan_id = table.splitlines()[0].split()[1]
    assert 'dry-run: A' in ask('run', plan_id, '--dry-run')
    diff = ask('plan', '--diff', plan_id, '--apply-calibration')
    assert 'skipped=1 (A)' in diff and 'planned=1 executed=0' in diff
    assert '| A | coder | deterministic | - | - |' in diff
    assert not (tmp_path / 'state' / 'plan_runs.tsv').exists()


def test_sandbox_environment_and_exit_cleanup(tmp_path, monkeypatch):
    monkeypatch.setenv('GIT_DIR', str(tmp_path / 'poisoned'))
    for name in ('discard', 'keep'):
        (tmp_path / name).mkdir()
    code = '''
import sys
from pathlib import Path
import sandbox
root = Path(sys.argv[1])
sandbox._ACTIVE.update([root / 'discard', root / 'keep'])
sandbox.keep(root / 'keep')
with sandbox.worker_env():
    assert sandbox.os.environ['WOS_SANDBOX'] == '1'
    assert 'GIT_DIR' not in sandbox.os.environ
assert 'GIT_DIR' in sandbox.os.environ
'''
    env = {**os.environ, 'PYTHONPATH': str(WORKSPACE_ROOT / 'core/tools/delegate')}
    subprocess.run([sys.executable, '-c', code, str(tmp_path)], check=True, env=env)
    assert not (tmp_path / 'discard').exists()
    assert (tmp_path / 'keep').is_dir()


def test_run_step_records_actual_tok_when_some_results_have_zero_tokens(tmp_path, monkeypatch):
    candidates = [route('sol', 'codex', 'openai', id='model')]
    monkeypatch.setattr(workers, 'catalog', lambda: candidates)
    monkeypatch.setattr(workers, 'busy_pools', lambda: set())
    tool = _tool()
    calls = iter([
        workers.Result('sol', 'model', 'ok', 'done', 0.05, 450),
        workers.Result('other', 'model', 'ok', 'done', 0.0, 0),
    ])
    monkeypatch.setattr(workers, 'call', lambda *a, **kw: next(calls))
    p = make_plan(tmp_path, candidates, step('A'))
    actual = plan.run_plan(p['plan_id'], state_dir=tmp_path, root=tmp_path, runner=tool.run_step)
    assert actual['actual_tok'] == 450


def _reroute_plan(tmp_path, monkeypatch, *steps):
    candidates = [route('author', 'paid', 'openai', id='original', external=False, caps='code,vision'),
                  route('fallback', 'backup', 'google', id='alternate'),
                  route('same-vendor', 'other', 'openai', id='another'),
                  route('weak', 'extra', 'anthropic', weakness='too weak')]
    monkeypatch.setattr(workers, 'catalog', lambda: candidates)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    return make_plan(tmp_path, candidates, *steps)


@pytest.fixture(params=['reroute', 'record'])
def change_route(request, tmp_path):
    if request.param == 'reroute':
        return lambda pid, sid, name: plan_ops.reroute_step(pid, sid, name, state_dir=tmp_path)
    return lambda pid, sid, name: plan_ops.record_step(pid, sid, route=name, state_dir=tmp_path)


@pytest.mark.parametrize(('author', 'target', 'new_route'), [
    ({'depends_on': ['test']}, 'review', 'same-vendor'),
    ({'author_vendor': 'openai'}, 'review', 'same-vendor'),
    ({'depends_on': ['test']}, 'edit', 'fallback'),
])
def test_changed_routes_preserve_critic_independence(tmp_path, monkeypatch, change_route, author, target, new_route):
    p = _reroute_plan(tmp_path, monkeypatch, step('edit', pin='author'),
                      step('test', kind='deterministic', depends_on=['edit']),
                      step('review', role='critic', **author))
    pid = p['plan_id']
    with pytest.raises(ValueError, match='critic needs an independent vendor'):
        change_route(pid, target, new_route)
    if target == 'review':
        with pytest.raises(ValueError, match='critic needs an independent vendor'):
            plan_ops.record_step(pid, target, route='manual:openai', state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p
    assert not (tmp_path / 'plan_runs.tsv').exists()


@pytest.mark.parametrize(('constraints', 'why'), [({'sensitive': True}, 'sensitive'),
                                                  ({'requires': ['vision']}, 'missing:vision')])
def test_changed_routes_enforce_worker_constraints(tmp_path, monkeypatch, change_route, constraints, why):
    p = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author', **constraints))
    pid = p['plan_id']
    with pytest.raises(ValueError, match=why):
        change_route(pid, 'A', 'fallback')
    with pytest.raises(ValueError, match=why):
        plan_ops.record_step(pid, 'A', route='manual:google', state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p
    assert not (tmp_path / 'plan_runs.tsv').exists()


def test_run_auto_selects_rerouted_step_without_logging_failure(tmp_path, monkeypatch, capsys):
    p = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author'),
                      step('B', kind='human', role='critic', depends_on=['A']))
    pid = p['plan_id']
    assert plan.cli(['plan', '--reroute', pid, 'A', 'fallback', '--reason', 'switch before running'], None, None, None) == 0
    assert not (tmp_path / 'plan_runs.tsv').exists()
    updated = plan_ops.load_plan(tmp_path, pid)
    assert capsys.readouterr().out == plan.format_plan(updated, details=True) + '\n'
    a = updated['steps'][0]
    assert (a['route'], a['pool'], a['model'], a['vendor'], a['reason']) == (
        'fallback', 'backup', 'alternate', 'google', 'switch before running',
    )
    plan.run_plan(pid, state_dir=tmp_path, root=tmp_path, runner=lambda s, r: {'status': 'ok'})
    rows = pool.read_table(tmp_path / 'plan_runs.tsv')
    assert [(r['step_id'], r['route'], r['status']) for r in rows] == [('A', 'fallback', 'ok')]
    diff = plan.diff_plan(pid, apply_calibration=True, state_dir=tmp_path)
    assert 'skipped=1 (B)' in diff and 'failures=0' in diff
    assert '| A | coder | author → fallback | ok |' in diff
    calibration = {r['route']: r for r in pool.read_table(tmp_path / 'plan_calibration.tsv')}
    assert set(calibration) == {'fallback'} and calibration['fallback']['fail_rate'] == '0.0'


def test_run_reads_route_after_plan_lock_acquisition(tmp_path, monkeypatch):
    pid = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author'))['plan_id']
    locked = pool.locked

    @contextmanager
    def wait_for_reroute(path):
        if path == tmp_path / 'plans' / (pid + '.lock'):
            monkeypatch.setattr(pool, 'locked', locked)
            plan_ops.reroute_step(pid, 'A', 'fallback', state_dir=tmp_path)
        with locked(path):
            yield

    monkeypatch.setattr(pool, 'locked', wait_for_reroute)
    result = plan.run_plan(pid, 'A', state_dir=tmp_path, root=tmp_path, runner=lambda s, r: {'status': 'ok'})
    assert result['route'] == 'fallback'


def test_reroute_back_reopens_route_and_preserves_real_failure(tmp_path, monkeypatch):
    p = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author'))
    pid = p['plan_id']
    plan.run_plan(pid, state_dir=tmp_path, runner=lambda s, r: {'status': 'fail'})
    with pytest.raises(ValueError, match='no runnable'):
        plan.run_plan(pid, state_dir=tmp_path, dry_run=True)
    plan_ops.reroute_step(pid, 'A', 'fallback', state_dir=tmp_path)
    plan_ops.reroute_step(pid, 'A', 'author', state_dir=tmp_path)
    assert 'skipped=1 (A)' in plan.diff_plan(pid, state_dir=tmp_path)
    assert plan.run_plan(pid, state_dir=tmp_path, dry_run=True)['route'] == 'author'
    rows = pool.read_table(tmp_path / 'plan_runs.tsv')
    assert [(r['route'], r['status']) for r in rows] == [('author', 'fail')]


@pytest.mark.parametrize('vendor', ['google', 'human'])
def test_record_manual_route_updates_diff_and_protects_completed_route(tmp_path, monkeypatch, capsys, vendor):
    constraints = {'sensitive': True, 'requires': ['vision']} if vendor == 'human' else {}
    pid = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author', **constraints))['plan_id']
    name = f'manual:{vendor}'
    assert plan.cli(['plan', '--record', pid, 'A', '--status', 'ok', '--route', name, '--reason', 'finished'], None, None, None) == 0
    diff = capsys.readouterr().out
    assert 'skipped=0' in diff and f'| A | coder | author → {name} | ok | - |' in diff
    updated = plan_ops.load_plan(tmp_path, pid)
    a = updated['steps'][0]
    assert (a['route'], a['pool'], a['vendor'], a['reason']) == (name, 'external', vendor, 'finished')
    with pytest.raises(ValueError, match='step already completed'):
        plan_ops.record_step(pid, 'A', route='same-vendor', status='fail', state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == updated
    assert [(r['route'], r['status']) for r in pool.read_table(tmp_path / 'plan_runs.tsv')] == [(name, 'ok')]


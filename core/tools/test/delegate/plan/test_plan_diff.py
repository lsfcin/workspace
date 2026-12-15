"""Deterministic orchestration and quota pacing, with all state under tmp_path."""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

import plan
import pool
import workers
from conftest import WORKSPACE_ROOT
from test_delegation import _tool

NOW = dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc)


import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_plan_pool import make_plan, route, step

def logged(p, sid, route_name, seconds, tokens, **extra):
    return {'plan_id': p['plan_id'], 'step_id': sid, 'role': 'coder', 'route': route_name, 'pool': 'paid',
            'expect_s': 180, 'actual_s': seconds, 'expect_tok': 45000, 'actual_tok': tokens,
            'status': 'ok', 'retries': 0, 'critic_verdict': '-', 'ts': '2026-12-15T12:02:00+00:00', **extra}


def test_diff_dedup_skips_unplanned_and_calibrates(tmp_path):
    candidates = [route('author', 'paid', 'a')]
    p = make_plan(tmp_path, candidates, step('A'), step('B'), step('C'))
    pool.append_run(tmp_path, logged(p, 'A', 'author', 90, 9000, retries=1, critic_verdict='fail'))
    pool.append_run(tmp_path, logged(p, 'outside', 'other', 240, '-', status='fail'))
    (tmp_path / 'workers.tsv').write_text(
        '2026-12-15T11:00:00Z\tauthor\tmodel\tcoder\tok\t3\n'
        '2026-12-15T12:01:00Z\tauthor\tmodel\tcoder\tfail\t15\n'
        '2026-12-15T12:02:00Z\tauthor\tmodel\tcoder\tok\t90\t\t-\t9000\n'
        '2026-12-15T12:05:00Z\tauthor\tmodel\tcoder\tok\t110\t\t-\t11000\n', encoding='utf-8', newline='\n')
    diff = plan.diff_plan(state_dir=tmp_path, apply_calibration=True, now=NOW)
    assert 'planned=3 executed=2' in diff and 'skipped=1 (C)' in diff and 'unplanned=1' in diff
    assert 'retries=1 failures=1 critic_rejections=1' in diff and len(diff.splitlines()) <= 12
    rows = pool.read_table(tmp_path / 'plan_calibration.tsv')
    assert rows[0]['n'] == '2'
    calibrated = make_plan(tmp_path, candidates, step('new'))['steps'][0]
    assert (calibrated['expect_s'], calibrated['cap_s']) == (100, 160)
    assert (calibrated['expect_tok'], calibrated['cap_tok']) == (10000, 11000)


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
    env = {**os.environ, 'WOS_DELEGATE_STATE': str(tmp_path / 'state')}
    def ask(*args):
        return subprocess.check_output([WORKSPACE_ROOT / 'core/run', 'tools/delegate/ask', *args],
                                       cwd=WORKSPACE_ROOT, env=env, encoding='utf-8')
    assert ask('plan', '--diff').strip() == 'plan-diff: no plans found'
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'goal': 'smoke', 'steps': [step('A', kind='deterministic')]}), encoding='utf-8', newline='\n')
    table = ask('plan', str(spec))
    plan_id = table.splitlines()[0].split()[1]
    assert 'dry-run: A' in ask('run', plan_id, '--dry-run')
    assert '[SKIPPED] skipped=1 (A)' in ask('plan', '--diff', plan_id, '--apply-calibration')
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


def test_diff_handles_missing_plan_short_rows_and_waive(tmp_path):
    assert plan.diff_plan('missing-plan', state_dir=tmp_path) == 'plan-diff: no plans found'
    candidates = [route('author', 'paid', 'a')]
    p = make_plan(tmp_path, candidates, step('A'), step('B'))
    # Short row without critic_verdict column (csv.DictReader produces None)
    (tmp_path / 'plan_runs.tsv').write_text(
        '\t'.join(pool.RUNS) + '\n'
        + f'{p["plan_id"]}\tA\tcoder\tauthor\tpaid\t180\t90\t45000\t5000\tok\t0\n',
        encoding='utf-8', newline='\n')
    waived = plan.waive_plan(p['plan_id'], 'B', state_dir=tmp_path)
    assert waived == ['B']
    diff = plan.diff_plan(p['plan_id'], state_dir=tmp_path)
    assert 'planned=2 executed=2' in diff and 'skipped=0' in diff and 'failures=0' in diff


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

# Honest reroute/record validation and pool/verify edge tests.
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import critic  # noqa: E402
import delegation  # noqa: E402
import plan  # noqa: E402
import plan_ops  # noqa: E402
from test_plan_diff import _reroute_plan, step  # noqa: E402
from test_plan_pool import make_plan, route  # noqa: E402


def test_record_fail_defaults_to_current_route(tmp_path, monkeypatch):
    monkeypatch.setenv('WOS_SESSION_ID', 'latest-plan')
    p = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author'))
    rerouted = plan_ops.reroute_step(None, 'A', 'fallback', state_dir=tmp_path)
    assert plan_ops.record_step(None, 'A', status='fail', state_dir=tmp_path) == rerouted
    [row] = plan_ops.runs(tmp_path, p['plan_id'])
    assert (row['step_id'], row['route'], row['status']) == ('A', 'fallback', 'fail')
    assert plan_ops.current_attempt(rerouted['steps'][0], row)
    plan_ops.record_step(None, 'A', state_dir=tmp_path)
    with pytest.raises(ValueError, match='step already completed'):
        plan_ops.reroute_step(None, 'A', 'author', state_dir=tmp_path)
    with pytest.raises(ValueError, match='step already completed'):
        plan_ops.record_step(None, 'A', state_dir=tmp_path)


@pytest.mark.parametrize(('name', 'weakness', 'depleted'), [
    ('claude-high', '-', '-'), ('weak', 'too weak', '-'), ('later-depleted', '-', 'quota'),
])
def test_record_pinned_route_for_both_outcomes(tmp_path, monkeypatch, name, weakness, depleted):
    candidate = route(name, 'paid', 'anthropic', weakness=weakness)
    p = make_plan(tmp_path, [candidate], step('A', role='critic', pin=name))
    pid = p['plan_id']
    assert p['steps'][0]['route'] == name
    monkeypatch.setattr(plan_ops.workers, 'catalog', lambda: [dict(candidate, depleted=depleted)])
    assert plan_ops.record_step(pid, 'A', status='fail', state_dir=tmp_path) == p
    assert plan_ops.record_step(pid, 'A', status='ok', state_dir=tmp_path) == p
    assert [(r['route'], r['status']) for r in plan_ops.runs(tmp_path, pid)] == [(name, 'fail'), (name, 'ok')]


@pytest.mark.parametrize('kind', ['deterministic', 'human'])
def test_record_non_worker_rejects_worker_routes_and_can_restore_native_route(tmp_path, monkeypatch, kind):
    p = _reroute_plan(tmp_path, monkeypatch, step('A', kind=kind))
    pid = p['plan_id']
    for name in ('fallback', 'manual:google'):
        with pytest.raises(ValueError, match=f'{kind} step requires route'):
            plan_ops.record_step(pid, 'A', route=name, status='fail', state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p and not plan_ops.runs(tmp_path, pid)

    p['steps'][0].update(route='fallback', vendor='google', pool='backup')
    plan_ops.save_plan(tmp_path, p)
    with pytest.raises(ValueError, match=f'{kind} step requires route'):
        plan_ops.record_step(pid, 'A', status='fail', state_dir=tmp_path)
    manual = plan_ops.record_step(pid, 'A', route='manual:human', status='fail', state_dir=tmp_path)['steps'][0]
    assert (manual['route'], manual['vendor'], manual['pool']) == ('manual:human', '-', 'external')
    native = plan_ops.record_step(pid, 'A', route=kind, state_dir=tmp_path)['steps'][0]
    assert (native['route'], native['vendor'], native['pool']) == (kind, '-', '-')


def test_critic_with_write_paths_counts_as_author(tmp_path, monkeypatch):
    p = _reroute_plan(tmp_path, monkeypatch, step('edit', role='critic', pin='author', write_paths=['review.py']),
                      step('review', role='critic', pin='fallback', depends_on=['edit']))
    pid = p['plan_id']
    assert p['steps'][1]['rejected']['same-vendor'] == 'critic needs an independent vendor'
    with pytest.raises(ValueError, match='conflicts with review: critic needs an independent vendor'):
        plan_ops.reroute_step(pid, 'edit', 'fallback', state_dir=tmp_path)
    plan_ops.record_step(pid, 'edit', state_dir=tmp_path)
    with pytest.raises(ValueError, match='critic needs an independent vendor'):
        plan_ops.record_step(pid, 'review', route='same-vendor', state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p


def test_record_ok_checks_dependencies_after_route_validation(tmp_path, monkeypatch):
    p = _reroute_plan(tmp_path, monkeypatch, step('T1'), step('T2', pin='author', depends_on=['T1']),
                      step('T3', role='critic', depends_on=['T2']))
    pid = p['plan_id']
    with pytest.raises(ValueError, match='weak at review'):
        plan_ops.record_step(pid, 'T3', route='weak', status='fail', state_dir=tmp_path)
    for name in ('author', 'same-vendor'):
        with pytest.raises(ValueError, match='unfinished dependencies: T1'):
            plan_ops.record_step(pid, 'T2', route=name, state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p
    assert not plan_ops.runs(tmp_path, pid)
    plan_ops.record_step(pid, 'T2', status='fail', state_dir=tmp_path)
    with pytest.raises(ValueError, match='unfinished dependencies: T2'):
        plan_ops.record_step(pid, 'T3', route='weak', state_dir=tmp_path)
    plan_ops.waive_plan(pid, 'T1', state_dir=tmp_path)
    plan_ops.record_step(pid, 'T2', state_dir=tmp_path)
    plan_ops.record_step(pid, 'T3', route='weak', state_dir=tmp_path)
    assert [(r['step_id'], r['status']) for r in plan_ops.runs(tmp_path, pid)] == [
        ('T2', 'fail'), ('T1', 'waived'), ('T2', 'ok'), ('T3', 'ok')]


@pytest.mark.parametrize(('action', 'name'), [
    ('reroute', 'typo-xyz'), ('reroute', 'manual'), ('reroute', 'manual:google'), ('reroute', 'manual:human'),
    ('record', 'typo-xyz'), ('record', 'manual'), ('record', 'manual:antropic'),
])
def test_rejects_invalid_routes_without_mutating_plan(tmp_path, monkeypatch, action, name):
    p = _reroute_plan(tmp_path, monkeypatch, step('A', pin='author'))
    pid = p['plan_id']
    with pytest.raises(ValueError, match='unknown'):
        if action == 'reroute':
            plan_ops.reroute_step(pid, 'A', name, state_dir=tmp_path)
        else:
            plan_ops.record_step(pid, 'A', route=name, state_dir=tmp_path)
    assert plan_ops.load_plan(tmp_path, pid) == p and not (tmp_path / 'plan_runs.tsv').exists()


@pytest.mark.parametrize(('status', 'stamp', 'chosen'), [
    ('quota', '2026-12-15T11:00:00Z', 'sol'), ('fail', '2026-12-13T11:00:00Z', 'sol'),
    ('fail', '2026-12-15T11:00:00Z', '-'),
])
def test_only_recent_execution_failures_exclude_worker(tmp_path, status, stamp, chosen):
    (tmp_path / 'workers.tsv').write_text(f'{stamp}\tsol\tmodel\tcoder\t{status}\t30\n' * 3, encoding='utf-8', newline='\n')
    assert make_plan(tmp_path, [route('sol', 'codex', 'openai')], step('A'))['steps'][0]['route'] == chosen


def test_verify_never_skips_critic(tmp_path, monkeypatch, capsys):
    for extra in ({}, {'writes': ['a.py'], 'checks': ['true']}):
        contract = delegation.parse(plan.task_spec('x', verify='never', **extra)['steps'][0]['contract'])
        assert contract['critic'] == 'never'
        assert not critic.needs_critic({'review': 'needed'}, contract)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    with pytest.raises(SystemExit):
        plan.cli(['run', 'some-plan', '--verify', 'never'], None, {'coder': ''}, None)
    assert '--verify requires --task' in capsys.readouterr().err

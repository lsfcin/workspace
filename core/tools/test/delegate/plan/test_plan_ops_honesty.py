# Honest reroute/record validation and pool/verify edge tests.
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import critic  # noqa: E402
import delegation  # noqa: E402
import plan  # noqa: E402
import plan_ops  # noqa: E402
import pool  # noqa: E402
import read_route  # noqa: E402
import spend_gate  # noqa: E402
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


@pytest.fixture
def extreme_routes(tmp_path, monkeypatch):
    rows = [route('claude-high', 'paid', 'anthropic', trap='EXTREME COST', caps='code'),
            route('sol', 'standard', 'openai')]
    monkeypatch.setattr(plan_ops.workers, 'catalog', lambda: rows)
    monkeypatch.setattr(spend_gate, 'live', lambda: True)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    return rows


@pytest.mark.parametrize('field', ['pin', 'worker'])
@pytest.mark.parametrize('extra', [{}, {'allow_extreme': 'yes'}, {'allow_extreme': True}])
def test_extreme_pin_never_falls_back(tmp_path, extreme_routes, field, extra):
    p = make_plan(tmp_path, extreme_routes, step('A', **{field: 'claude-high'}, **extra),
                  step('B', role='critic', depends_on=['A']))
    author, review = p['steps']
    assert author['vendor'] == 'anthropic'
    assert review['rejected']['claude-high'] == 'critic needs an independent vendor'
    if extra.get('allow_extreme') is True:
        assert author['route'] == 'claude-high'
    else:
        assert author['route'] == '-' and not author['candidates']
        assert author['rejected']['claude-high'] == 'extreme cost'


def _build_cli(tmp_path, *steps):
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'goal': 'test', 'steps': steps}), encoding='utf-8', newline='\n')
    return plan.cli(['plan', str(spec)], None, None, None)


def test_blocked_pin_cli_build_fails_and_redisplay_succeeds(tmp_path, extreme_routes, capsys):
    assert _build_cli(tmp_path, step('A', worker='claude-high'), step('B', pin='claude-high')) == 1
    [saved] = (tmp_path / 'plans').glob('*.json')
    shown = capsys.readouterr()
    assert f'Plan {saved.stem}' in shown.out and 'extreme cost' in shown.out
    for sid in ('A', 'B'):
        command = f'core/run tools/delegate/ask plan --reroute {saved.stem} {sid} claude-high'
        assert f'{command} # run requires CODE with spend-approval on' in shown.err.splitlines()
    assert plan.cli(['plan', saved.stem], None, None, None) == 0
    assert capsys.readouterr() == (shown.out, '')


@pytest.mark.parametrize(('enabled', 'allow', 'accepted'), [(True, None, True), (False, 'yes', False), (False, True, True)])
def test_extreme_reroute_obeys_spend_approval(tmp_path, monkeypatch, extreme_routes, enabled, allow, accepted):
    monkeypatch.setattr(spend_gate, 'live', lambda: enabled)
    p = make_plan(tmp_path, extreme_routes, step('A', pin='sol', allow_extreme=allow))
    pid = p['plan_id']
    if accepted:
        updated = plan_ops.reroute_step(pid, 'A', 'claude-high', state_dir=tmp_path)
        assert updated['steps'][0]['route'] == 'claude-high'
    else:
        with pytest.raises(ValueError, match='extreme cost'):
            plan_ops.reroute_step(pid, 'A', 'claude-high', state_dir=tmp_path)
        assert plan_ops.load_plan(tmp_path, pid) == p


@pytest.mark.parametrize('status', ['ok', 'fail'])
def test_extreme_record_works_with_spend_approval_off(tmp_path, monkeypatch, extreme_routes, status):
    monkeypatch.setattr(spend_gate, 'live', lambda: False)
    p = make_plan(tmp_path, extreme_routes, step('A', pin='claude-high'))
    pid = p['plan_id']
    assert plan.cli(['plan', '--record', pid, 'A', '--route', 'claude-high', '--status', status], None, None, None) == 0
    assert plan_ops.load_plan(tmp_path, pid)['steps'][0]['route'] == 'claude-high'
    [logged] = plan_ops.runs(tmp_path, pid)
    assert (logged['route'], logged['status']) == ('claude-high', status)


@pytest.mark.parametrize(('enabled', 'extra', 'reason'), [
    (False, {}, 'extreme cost'), (True, {'requires': ['vision'], 'pin_override': True}, 'missing:vision'),
    (True, {'role': 'critic', 'author_vendor': 'anthropic'}, 'critic needs an independent vendor'),
])
def test_blocked_hint_reports_rejection(tmp_path, monkeypatch, extreme_routes, enabled, extra, reason):
    monkeypatch.setattr(spend_gate, 'live', lambda: enabled)
    p = make_plan(tmp_path, extreme_routes, step('A', pin='claude-high', **extra))
    assert plan_ops.blocked_hint(p, state_dir=tmp_path) == f'plan {p["plan_id"]} · A: claude-high: {reason}'


@pytest.mark.parametrize('reason', ['pool busy', 'pool cooling'])
def test_transient_block_cli_succeeds_without_hint(tmp_path, monkeypatch, extreme_routes, capsys, reason):
    if reason == 'pool busy':
        monkeypatch.setattr(pool, 'active_pools', lambda _: {'standard'})
    else:
        pool.record_cooldown('standard', 3600, tmp_path / 'pools.tsv')
    assert _build_cli(tmp_path, step('A')) == 0
    shown = capsys.readouterr()
    assert reason in shown.out and 'extreme cost' in shown.out
    assert '--reroute' not in shown.out and not shown.err


@pytest.mark.parametrize('actions', [
    [('A', 'A', '-'), (None, 'B', 'human')],
    [('B', 'B', 'human'), ('A', 'A', '-')],
], ids=['blocked-worker-first', 'human-first'])
def test_waive_logs_blocked_step_and_non_worker_plan(tmp_path, extreme_routes, capsys, actions):
    p = make_plan(tmp_path, extreme_routes, step('A', pin='claude-high'), step('B', kind='human'))
    pid = p['plan_id']
    log = tmp_path / 'plan_waives.tsv'
    for requested, sid, route_name in actions:
        assert plan_ops.waive_plan(pid, requested, state_dir=tmp_path) == [sid]
        assert f'warning: waived {pid}/{sid} (route {route_name})' in capsys.readouterr().err
        rows = plan_ops.runs(tmp_path, pid)
        assert log.read_text(encoding='utf-8').splitlines() == [
            f'{row["ts"]}\t{pid}\t{row["step_id"]}\t{row["route"]}' for row in rows]
    assert not plan_ops.blocked_hint(p, state_dir=tmp_path)


@pytest.mark.parametrize('route_details', [{'vendor': 'anthropic'}, {'worker': ''}])
def test_read_rejects_route_without_worker(tmp_path, monkeypatch, capsys, route_details):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setattr(read_route, 'select_route', lambda *a, **kw: (route_details, 'blocked', [], {}))
    assert read_route.cli(['read', 'survey'], None, {'gatherer'}, lambda: {'survey'}) == 1
    assert capsys.readouterr().err == 'blocked\n'

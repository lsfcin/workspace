"""Deterministic orchestration and quota pacing, with all state under tmp_path."""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

import critic
import delegation
import plan
import plan_ops
import pool
import workers
from conftest import WORKSPACE_ROOT
from test_delegation import _tool

NOW = dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc)


def route(name, quota, vendor, job='coder', **extra):
    return dict(worker=name, pool=quota, vendor=vendor, level='medium', job=job, **extra)


def step(sid, **extra):
    return {'id': sid, 'task': sid, 'role': 'coder', **extra}


def make_plan(tmp_path, candidates, *steps, **spec):
    return plan.build_plan({'goal': 'test the plan', 'steps': list(steps), **spec},
                           candidates=candidates, root=tmp_path, state_dir=tmp_path, now=NOW)


def benchmark(tmp_path, *rows):
    path = tmp_path / 'core' / 'benchmarks.txt'
    path.parent.mkdir()
    path.write_text('# worker\teffort\tcost_usd\treview\tcode\n' + '\n'.join('\t'.join(row) for row in rows), encoding='utf-8', newline='\n')
    return path


def test_weekly_slack_and_quota_order(tmp_path):
    rows = {
        'agy-3p': {'used_pct': 10, 'reset_at': '2026-12-17T12:00:00Z'},
        'codex': {'used_pct': 80, 'reset_at': '2026-12-22'},
        'agy-gemini-pro': {'used_pct': 45, 'reset_at': '-'},
    }
    assert pool.weekly_slack(rows['agy-3p'], NOW) == 45
    assert pool.weekly_slack({'used_pct': 90, 'reset_at': '2026-12-14'}, NOW) == 20
    assert pool.weekly_slack({'used_pct': 30, 'reset_at': '2027-01-01'}, NOW) == 10
    assert pool.weekly_slack(rows['agy-gemini-pro'], NOW) == pytest.approx(55 / 3.5)
    candidates = [route('sol', 'codex', 'openai'), route('neon', 'agy-gemini-pro', 'google'),
                  route('sonnet-agy', 'agy-3p', 'anthropic')]
    assert [r['worker'] for r in pool.rank_candidates(candidates, rows, set(), NOW)] == ['sonnet-agy', 'neon', 'sol']
    pool.save_pools(rows, tmp_path / 'pools.tsv')
    assert make_plan(tmp_path, candidates, step('A'))['steps'][0]['route'] == 'sonnet-agy'


def test_cooling_busy_and_dead_pids(tmp_path):
    path = tmp_path / 'pools.tsv'
    pool.record_cooldown('codex', 60, path, now=NOW)
    pool.record_cooldown('codex', 30, path, now=NOW)
    quotas = pool.load_pools(path)
    assert pool.is_cooling(quotas['codex'], NOW)
    assert not pool.is_cooling(quotas['codex'], NOW + dt.timedelta(seconds=60))
    active = tmp_path / 'active_workers'
    active.mkdir()
    for name, pid in [('free', os.getpid()), ('agy-3p', 2_000_000_000)]:
        (active / f'{name}.json').write_text(json.dumps(dict(pool=name, pid=pid)), encoding='utf-8', newline='\n')
    (active / 'bad.json').write_text('{', encoding='utf-8', newline='\n')
    (active / 'recycled.json').write_text(json.dumps(dict(pool='agy-gemini-pro', pid=os.getpid(), start_time=-1)), encoding='utf-8', newline='\n')
    busy = pool.active_pools(active)
    assert busy == {'free'}
    candidates = [route('sol', 'codex', 'openai'), route('glm', 'free', 'zhipu'), route('sonnet-agy', 'agy-3p', 'anthropic')]
    assert [r['worker'] for r in pool.rank_candidates(candidates, quotas, busy, NOW)] == ['sonnet-agy']
    assert make_plan(tmp_path, candidates, step('A'))['steps'][0]['route'] == 'sonnet-agy'


@pytest.mark.parametrize(('steps', 'error'), [
    ([step('A', depends_on=['B']), step('B', depends_on=['A'])], 'cycle'),
    ([step('A', depends_on=['missing'])], 'missing dependencies'),
    ([step('A', write_paths=['src/']), step('B', write_paths=['src/./mod.py'])], 'overlapping write_paths'),
    ([step('A'), step('A')], 'duplicate step'),
])
def test_rejects_invalid_dag(tmp_path, steps, error):
    with pytest.raises(ValueError, match=error):
        make_plan(tmp_path, [], *steps)


def test_transitive_dependencies_allow_sequential_shared_writes(tmp_path):
    p = make_plan(tmp_path, [], step('C', depends_on=['B'], write_paths=['src/a']),
                  step('A', write_paths=['src/']), step('B', depends_on=['A']))
    assert [s['id'] for s in p['steps']] == ['A', 'B', 'C']


def test_critic_excludes_transitive_author_vendor(tmp_path):
    benchmark(tmp_path, ('sol', 'medium', '1', '-', '95'), ('same-vendor', 'medium', '1', '99'),
              ('hydrogen', 'medium', '1', '80'))
    candidates = [route('sol', 'codex', 'openai'), route('same-vendor', 'other', 'openai'),
                  route('hydrogen', 'agy-gemini-flash', 'google')]
    p = make_plan(tmp_path, candidates, step('review', role='critic', depends_on=['check']),
                  step('check', kind='deterministic', depends_on=['edit']), step('edit'))
    assert [s['route'] for s in p['steps']] == ['sol', 'deterministic', 'hydrogen']


@pytest.mark.parametrize('field', ['contract', 'task'])
@pytest.mark.parametrize('path_kind', ['parent', 'absolute', 'symlink', 'relative'])
def test_material_reads_only_relative_paths_inside_workspace(tmp_path, field, path_kind):
    root = tmp_path / 'workspace'
    root.mkdir()
    outside = tmp_path / 'outside.md'
    outside.write_text('outside content', encoding='utf-8', newline='\n')
    inside = root / 'inside.md'
    inside.write_text('inside content', encoding='utf-8', newline='\n')
    if path_kind == 'symlink':
        (root / 'link.md').symlink_to(outside)
    prompt = {'parent': '../outside.md', 'absolute': str(outside), 'symlink': 'link.md', 'relative': 'inside.md'}[path_kind]
    assert plan.material(step('A', **{field: prompt}), root)[0] == ('inside content' if path_kind == 'relative' else prompt)


@pytest.mark.parametrize('name', ['codex', 'claude-high', 'custom-opus', 'custom-astra'])
def test_extreme_cost_requires_explicit_true(tmp_path, name):
    model = 'gpt-6.2-astra' if name == 'custom-astra' else 'claude-opus' if name == 'custom-opus' else name
    candidates = [route(name, 'paid', 'a', model=model)]
    p = make_plan(tmp_path, candidates, step('A'), step('B', allow_extreme=True), step('C', allow_extreme='yes'))
    assert [s['route'] for s in p['steps']] == ['-', name, '-']


@pytest.mark.parametrize('sensitive', [
    dict(sensitive=True), dict(read_paths=['academy/CNPq-proposal.md']),
    dict(write_paths=['dados/lgpd/clientes.csv']), dict(read_paths=['segredos.env']),
])
def test_sensitive_steps_require_nonfree_internal_route(tmp_path, sensitive):
    candidates = [route('free', 'free', 'vendor', external=False), route('remote', 'codex', 'vendor'),
                  route('private', 'internal-pool', 'private', external=False)]
    assert make_plan(tmp_path, candidates, step('A', **sensitive))['steps'][0]['route'] == 'private'
    assert make_plan(tmp_path, candidates[:2], step('B', **sensitive))['steps'][0]['route'] == '-'


def test_cost_gate_and_critic_benchmark_cross_vendor(tmp_path):
    benchmark(tmp_path, ('parent', 'medium', '0.8', '42'), ('expensive', 'medium', '1.8', '98'),
              ('good', 'medium', '0.8', '87'), ('cheap', 'medium', '0.5', '75'),
              ('author', 'medium', '0.5', '96', '90'), ('cheap', 'high', '99', '100'))
    candidates = [route('expensive', 'paid-1', 'c'), route('good', 'paid-2', 'b'),
                  route('cheap', 'paid-3', 'c'), route('author', 'free', 'a')]
    p = make_plan(tmp_path, candidates, step('A'), step('B', role='critic', depends_on=['A']),
                  step('C', role='critic', author_vendor='b'), step('D', role='critic', allow_extreme=True),
                  parent_worker='parent')
    assert {s['id']: s['route'] for s in p['steps']} == {'A': 'author', 'B': 'good', 'C': 'author', 'D': 'expensive'}


@pytest.mark.parametrize('with_benchmarks', [False, True])
def test_plan_prefers_healthy_routes_and_gives_caps_headroom(tmp_path, with_benchmarks):
    candidates = [route('glm', 'free', 'zhipu'), route('terra', 'codex', 'openai', job='vision'),
                  route('sol', 'codex', 'openai'), route('sonnet-agy', 'agy-3p', 'anthropic'),
                  route('hydrogen', 'agy-gemini-flash', 'google', job='critic-fast')]
    pool.save_pools({'codex': {'used_pct': 80}, 'agy-3p': {'used_pct': 10}}, tmp_path / 'pools.tsv')
    (tmp_path / 'workers.tsv').write_text(
        '2026-12-15T11:00:00Z\tglm\tmodel\tcoder\tfail\t30\n'
        '2026-12-15T11:00:00Z\tterra\tmodel\tcritic\tfail\t30\n'
        '2026-12-15T11:00:00Z\tsonnet-agy\tmodel\tcoder\tok\t60\n'
        '2026-12-15T11:10:00Z\tsonnet-agy\tmodel\tcoder\tok\t300\n'
        '2026-12-15T11:00:00Z\thydrogen\tmodel\tcritic\tok\t60\n', encoding='utf-8', newline='\n')
    if with_benchmarks:
        benchmark(tmp_path, ('glm', 'medium', '0', '99', '99'), ('terra', 'medium', '1', '100', '100'),
                  ('hydrogen', 'medium', '1', '80'), ('sol', 'medium', '1', '-', '90'))
    p = make_plan(tmp_path, candidates, step('edit'), step('review', role='critic', depends_on=['edit']))
    edit, review = p['steps']
    assert [edit['route'], review['route']] == ['sonnet-agy', 'hydrogen']
    assert (edit['expect_s'], edit['cap_s']) == (180, 300)
    assert (review['expect_s'], review['cap_s']) == (60, 120)
    fallback = make_plan(tmp_path, candidates[:2], step('edit'), step('review', role='critic'))
    assert [s['route'] for s in fallback['steps']] == ['glm', 'glm']


@pytest.mark.parametrize(('name', 'job'), [('terra', 'vision'), ('nemotron-vl', 'vision'), ('luna', 'describe')])
def test_plan_excludes_specialized_routes_from_code_and_review(tmp_path, name, job):
    p = make_plan(tmp_path, [route(name, 'paid', 'vendor', job=job)], step('edit'), step('review', role='critic'))
    assert [s['route'] for s in p['steps']] == ['-', '-']


def test_table_and_plan_are_deterministic(tmp_path):
    steps = [step('A', contract='first | second', kind='deterministic'), step('B', role='critic')]
    first = make_plan(tmp_path, [], *steps)
    assert first == make_plan(tmp_path, [], *steps)
    assert json.loads((tmp_path / 'plans' / f'{first["plan_id"]}.json').read_text(encoding='utf-8')) == first
    text = plan.format_plan(first)
    assert '| ID / Task | Role | Contract | Route (Pool) | ~Tok | ETA / Cap |' in text
    assert 'first &#124; second' in text
    assert all(len(line.strip('|').split('|')) == 6 for line in text.splitlines()[1:])


@pytest.mark.parametrize('key', ['CLAUDE_CODE_SESSION_ID', 'CODEX_SESSION_ID'])
def test_implicit_waive_stays_in_own_session(tmp_path, monkeypatch, key):
    for name in plan_ops.SESSION_ENV:
        monkeypatch.delenv(name, raising=False)
    pid = make_plan(tmp_path, [], step('A'), session_id='other')['plan_id']
    with pytest.raises(ValueError, match='needs a session ID'):
        plan.waive_plan(state_dir=tmp_path)
    monkeypatch.setenv(key, 'mine')
    with pytest.raises(ValueError, match='invalid or missing plan ID'):
        plan.waive_plan(state_dir=tmp_path)
    assert plan.waive_plan(pid, state_dir=tmp_path) == ['A']


@pytest.mark.parametrize('field', ['pin', 'worker'])
def test_manual_route_drops_pin_and_alias(tmp_path, monkeypatch, field):
    candidates = [route('author', 'paid', 'openai'), route('fallback', 'backup', 'google')]
    monkeypatch.setattr(workers, 'catalog', lambda: candidates)
    pid = make_plan(tmp_path, candidates, step('A', **{field: 'author'}))['plan_id']
    assert plan_ops.reroute_step(pid, 'A', 'fallback', state_dir=tmp_path)['steps'][0]['route'] == 'fallback'
    plan_ops.record_step(pid, 'A', route='author', state_dir=tmp_path)


def test_attribution_window_ignores_other_sessions(tmp_path):
    def build(sid, minutes):
        return plan.build_plan({'goal': 'window', 'session_id': sid, 'steps': [step('A')]}, root=tmp_path, state_dir=tmp_path,
                               candidates=[route('sol', 'codex', 'openai')], now=NOW + dt.timedelta(minutes=minutes))
    mine, other = build('mine', 0), build('other', 1)
    (tmp_path / 'workers.tsv').write_text(''.join(
        f'2026-12-15T12:{m}:00Z\tsol\tmodel\tcoder\tok\t30\n' for m in ('05', '09')), encoding='utf-8', newline='\n')
    pool.append_run(tmp_path, dict(plan_id=other['plan_id'], step_id='A', role='coder', route='sol',
                                   status='ok', actual_s=30, ts='2026-12-15T12:05:00+00:00'))
    def stamps():
        steps = {s['id']: s for s in mine['steps']}
        return [r['ts'][14:16] for r in pool.worker_diff(tmp_path, mine, [], steps)]
    assert stamps() == ['09']
    build('mine', 7)
    assert stamps() == []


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

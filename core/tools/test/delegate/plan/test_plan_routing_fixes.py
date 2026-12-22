# Regression tests for plan.py parent exclusion, medium work preference, and benchmarks.txt staleness.
import datetime as dt
import os

import pytest

import plan
import plan_ops
import pool
import workers
from test_plan_pool import NOW, benchmark, make_plan, route, step


WEAK_JUDGES = {'local', 'nemotron', 'nemotron-vl', 'glm', 'terra', 'luna', 'deepseek'}


@pytest.mark.parametrize('free_route', [route('glm', 'free', 'zhipu'), route('glm', 'rolling', 'zhipu', cost='free')])
def test_cost_gate_allows_unpriced_free_route(tmp_path, free_route):
    benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '90'))
    candidates = [route('sol', 'codex', 'openai'), free_route, route('sonnet-agy', 'agy-3p', 'anthropic')]
    p = make_plan(tmp_path, candidates, step('A'), work='test', parent_worker='sol')
    assert p['steps'][0]['route'] == 'glm'


@pytest.mark.parametrize('work', ['draft', 'test'])
def test_medium_work_routes_away_from_unpriced_parent(tmp_path, work):
    benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '-'))
    neon = {**route('neon', 'agy-gemini-pro', 'google'), 'level': 'high'}
    medium = [route('sol', 'codex', 'openai'), route('sonnet-agy', 'agy-3p', 'anthropic'),
              route('hydrogen', 'agy-gemini-flash', 'google')]
    p = make_plan(tmp_path, [neon, *medium], step('A'), work=work, parent_worker='neon')
    assert p['steps'][0]['route'] in {r['worker'] for r in medium}

    pool.save_pools({r['pool']: {'cooldown_until': '2026-12-16'} for r in medium}, tmp_path / 'pools.tsv')
    p = make_plan(tmp_path, [neon, *medium], step('B'), work=work, parent_worker='neon')
    assert p['steps'][0]['route'] == 'neon'


def test_parent_exclusion_takes_precedence_over_medium_preference(tmp_path):
    benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '90'), ('neon', 'high', '0.35', '-', '70'))
    candidates = [route('sol', 'codex', 'openai'), {**route('neon', 'agy-gemini-pro', 'google'), 'level': 'high'}]
    p = make_plan(tmp_path, candidates, step('A'), work='draft', parent_worker='sol')
    assert p['steps'][0]['route'] == 'neon'


@pytest.mark.parametrize('work', ['draft', 'test'])
@pytest.mark.parametrize('price_high', [False, True])
def test_medium_work_prefers_priced_medium_to_high(tmp_path, work, price_high):
    rows = [('sol', 'medium', '0.41', '-', '-')]
    if price_high:
        rows.append(('neon', 'high', '0.10', '-', '99'))
    benchmark(tmp_path, *rows)
    candidates = [{**route('neon', 'agy-gemini-pro', 'google'), 'level': 'high'}, route('sol', 'codex', 'openai')]
    assert make_plan(tmp_path, candidates, step('A', work=work))['steps'][0]['route'] == 'sol'


@pytest.mark.parametrize('work', ['draft', 'test'])
@pytest.mark.parametrize(('price', 'expected'), [('-', 'sol'), ('0.45', 'neon')])
def test_medium_work_checks_reliability_before_upgrading_to_priced_high(tmp_path, work, price, expected):
    benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '90'), ('neon', 'high', price, '-', '99'))
    (tmp_path / 'workers.tsv').write_text(f'{NOW.isoformat()}\tsol\tmodel\tcoder\tfail\t30\n', encoding='utf-8', newline='\n')
    candidates = [{**route('neon', 'agy-gemini-pro', 'google'), 'level': 'high'}, route('sol', 'codex', 'openai')]
    assert make_plan(tmp_path, candidates, step('A'), work=work)['steps'][0]['route'] == expected


def test_medium_work_ranks_an_unknown_price_after_a_known_price(tmp_path):
    benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '-'))
    candidates = [route('hydrogen', 'agy-gemini-flash', 'google'), route('sol', 'codex', 'openai')]
    assert make_plan(tmp_path, candidates, step('A'), work='test')['steps'][0]['route'] == 'sol'


@pytest.mark.parametrize('age', [30, 31])
@pytest.mark.parametrize('date_source', ['comments', 'header', 'header_after_comment', 'mtime'])
def test_benchmark_staleness_uses_latest_date_or_mtime(tmp_path, age, date_source):
    path = benchmark(tmp_path, ('sol', 'medium', '0.41', '-', '90'))
    today = dt.date(2027, 2, 15)
    updated = today - dt.timedelta(days=age)
    if date_source == 'comments':
        older = updated - dt.timedelta(days=60)
        path.write_text(f'# Updated {updated}\n# Source consulted {older}\n' + path.read_text(encoding='utf-8'),
                        encoding='utf-8', newline='\n')
    elif date_source.startswith('header'):
        header, rows = path.read_text(encoding='utf-8').removeprefix('# ').split('\n', 1)
        preamble = '# Local benchmark data\n' if date_source == 'header_after_comment' else ''
        path.write_text(f'{preamble}{header}\t{updated}\n{rows}', encoding='utf-8', newline='\n')
    mtime_date = updated if date_source == 'mtime' else today
    mtime = dt.datetime.combine(mtime_date, dt.time(), dt.timezone.utc).timestamp()
    os.utime(path, (mtime, mtime))
    p = plan.build_plan({'goal': 'test staleness', 'steps': [step('A')]}, root=tmp_path, state_dir=tmp_path,
                        candidates=[route('sol', 'codex', 'openai')], now=NOW, today=today)
    if age > 30:
        warning, = p['warnings']
        assert 'refresh' in warning.lower() and 'core/benchmarks.txt' in warning
        assert warning in plan.format_plan(p)
    else:
        assert p['warnings'] == []
        assert 'Warning:' not in plan.format_plan(p)
    assert p['steps'][0]['route'] == 'sol'


def test_critic_never_routes_to_a_model_whose_weakness_rules_it_out_of_review(tmp_path):
    weak = 'too weak for the outside panel: wrong on midpoint shadow maps'
    nemotron = {**route('nemotron', 'free', 'nvidia', job='critic-high'), 'level': 'high', 'weakness': weak}
    strong = route('hydrogen', 'agy-gemini-flash', 'google', job='critic-fast', weakness='-')
    crit = step('C', role='critic')
    assert make_plan(tmp_path, [nemotron, strong], crit)['steps'][0]['route'] == 'hydrogen'
    assert make_plan(tmp_path, [nemotron], crit)['steps'][0]['route'] == '-'
    # the weakness only bars review: the same row still takes a coder step
    assert make_plan(tmp_path, [nemotron], step('A'))['steps'][0]['route'] == 'nemotron'


@pytest.mark.parametrize('role', ['advocate', 'opponent', 'mediator', 'critic', 'reviewer', 'verifier'])
def test_judging_roles_require_a_strong_route_in_the_real_catalog(tmp_path, role):
    judge = step('J', role=role)
    planned = make_plan(tmp_path, None, judge)['steps'][0]
    assert planned['route'] not in WEAK_JUDGES | {'-'}
    assert WEAK_JUDGES <= planned['rejected'].keys()

    weak = [row for row in workers.catalog() if row['worker'] in WEAK_JUDGES]
    blocked = make_plan(tmp_path, weak, judge)['steps'][0]
    assert blocked['route'] == '-'
    assert blocked['reason'].startswith('blocked: no eligible route')


@pytest.mark.parametrize('role', ['-', 'researcher'])
def test_review_work_rejects_weak_routes_even_when_available(tmp_path, role):
    weak = [dict(row, depleted='-') for row in workers.catalog() if row['worker'] in WEAK_JUDGES]
    planned = make_plan(tmp_path, weak, step('J', role=role, work='review'))['steps'][0]
    assert planned['route'] == '-'
    for worker in ('nemotron', 'glm', 'deepseek'):
        assert planned['rejected'][worker] == 'weak at review'
    for worker in ('nemotron-vl', 'terra', 'luna'):
        assert planned['rejected'][worker] == 'specialized route'


@pytest.mark.parametrize('source', ['spec', 'contract'])
def test_inherited_review_work_rejects_weak_route_on_plan_and_reroute(tmp_path, monkeypatch, source):
    candidates = [route('weak', 'free', 'a', weakness='too weak'), route('strong', 'paid', 'b')]
    monkeypatch.setattr(workers, 'catalog', lambda: candidates)
    spec = {'work': 'review'} if source == 'spec' else {}
    review = (step('J', role='researcher') if spec else
              plan.task_spec('Review the result', role='researcher', work='review')['steps'][0])
    built = make_plan(tmp_path, candidates, review, **spec)
    planned, = built['steps']
    assert planned['work'] == 'review'
    assert planned['route'] == 'strong'
    assert planned['rejected'] == {'weak': 'weak at review'}
    with pytest.raises(ValueError, match='weak: weak at review'):
        plan_ops.reroute_step(built['plan_id'], review['id'], 'weak', state_dir=tmp_path)


def test_plan_blocks_worker_after_three_recent_failures(tmp_path):
    (tmp_path / 'workers.tsv').write_text(
        f'{NOW.isoformat()}\tsol\tmodel\tgatherer\tfail\t30\n' * 3,
        encoding='utf-8', newline='\n',
    )
    planned, = make_plan(tmp_path, [route('sol', 'paid', 'a')], step('G', role='gatherer'))['steps']
    assert planned['route'] == '-'
    assert planned['rejected'] == {'sol': 'broken: 0 ok calls'}


@pytest.mark.parametrize('worker', ['nemotron', 'glm'])
def test_depleted_workers_are_skipped_for_non_judging_work(tmp_path, worker):
    row = next(r for r in workers.catalog() if r['worker'] == worker)
    assert row['depleted'] == '2026-12-21'
    gather = step('G', role='gatherer')
    assert make_plan(tmp_path, [dict(row, depleted='-')], gather)['steps'][0]['route'] == worker
    planned = make_plan(tmp_path, [row], gather)['steps'][0]
    assert planned['route'] == '-'
    assert planned['rejected'] == {worker: 'depleted'}


@pytest.mark.parametrize(('available', 'reason'), [(False, 'depleted'), (True, 'weak at review')])
def test_reroute_refuses_nemotron_for_a_judging_step(tmp_path, monkeypatch, capsys, available, reason):
    if available:
        catalog = [dict(row, depleted='-') if row['worker'] == 'nemotron' else row for row in workers.catalog()]
        monkeypatch.setattr(workers, 'catalog', lambda: catalog)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    p = make_plan(tmp_path, None, step('J', role='opponent'))
    with pytest.raises(SystemExit) as exc:
        plan.cli(['plan', '--reroute', p['plan_id'], 'J', 'nemotron'], None, None, None)
    assert exc.value.code == 2
    assert f'J: nemotron: {reason}' in capsys.readouterr().err


def test_task_spec_builds_a_one_step_plan_the_planner_accepts(tmp_path):
    spec = plan.task_spec('summarise the gate\nwith detail', 'gatherer')
    assert spec['goal'] == 'summarise the gate' and spec['steps'] == [
        {'id': 'T1', 'role': 'gatherer', 'write_paths': [], 'task': 'summarise the gate\nwith detail'}]
    built = make_plan(tmp_path, [route('glm', 'free', 'zhipu')], *spec['steps'])
    assert built['steps'][0]['route'] == 'glm' and (tmp_path / 'plans' / f'{built["plan_id"]}.json').is_file()


def test_task_spec_with_write_makes_an_artifact_contract(tmp_path):
    with pytest.raises(ValueError, match='--check'):
        plan.task_spec('edit it', 'coder', ['core/x.py'])
    with pytest.raises(ValueError, match='--task'):
        plan.task_spec('  ')
    spec = plan.task_spec('edit it', 'coder', ['core/x.py'], ['pytest -q'])
    contract = spec['steps'][0]['contract']
    parsed = plan.delegation.parse(contract)
    assert (parsed['return'], parsed['write_paths'], parsed['checks'], parsed['role']) == ('artifact', ['core/x.py'], ['pytest -q'], 'coder')
    built = make_plan(tmp_path, [route('sol', 'codex', 'openai')], *spec['steps'])
    assert built['steps'][0]['route'] == 'sol'

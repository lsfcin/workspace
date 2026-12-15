# Regression tests for plan.py parent exclusion, medium work preference, and benchmarks.txt staleness.
import datetime as dt
import os

import pytest

import plan
import pool
from test_plan_pool import NOW, benchmark, make_plan, route, step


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

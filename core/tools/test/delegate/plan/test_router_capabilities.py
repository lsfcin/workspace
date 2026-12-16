# Regression tests for capability-based routing, work validation, escalation, pinning, and estimates.
import json

import pytest

import plan
import pool
from conftest import WORKSPACE_ROOT
from test_plan_pool import NOW, make_plan, route, step


@pytest.mark.parametrize('source', ['step', 'contract', 'spec'])
@pytest.mark.parametrize('invalid', ['code', '', False, 0])
def test_invalid_work_reports_valid_works(tmp_path, source, invalid):
    task, spec = step('A'), {'work': 'draft'}
    if source == 'contract':
        task['contract'] = plan.delegation.render_contract({'work': invalid, 'role': 'coder'})
    else:
        (task if source == 'step' else spec)['work'] = invalid
    with pytest.raises(ValueError) as error:
        make_plan(tmp_path, [], task, **spec)
    assert str(error.value) == (
        f"A: work {invalid!r} is not in core/levels.txt "
        "(valid: draft, orchestrate, plan, review, search, survey, sweep, test, verify)"
    )
    assert not (tmp_path / 'plans').exists()


@pytest.mark.parametrize(('cap', 'fact'), [('vision', 'caps'), ('heavy-ram', 'env'), ('tools', 'tools')])
def test_capability_is_required_even_without_legacy_catalog_metadata(tmp_path, cap, fact):
    unknown = route('unknown', 'plain', 'a')
    facts = {'caps': {'caps': f'code, -, {cap},'}, 'env': {'env': f' , -, {cap},'}, 'tools': {'tools': 'tools'}}
    capable = route('capable', 'ready', 'b', **facts[fact])
    task = step('A', requires=[cap])
    planned = make_plan(tmp_path, [unknown, capable], task)['steps'][0]
    assert planned['route'] == 'capable'
    assert planned['rejected'] == {'unknown': f'missing:{cap}'}
    blocked = make_plan(tmp_path, [unknown], task)['steps'][0]
    assert blocked['route'] == '-'
    assert blocked['reason'] == f'blocked: no eligible route (missing:{cap})'
    assert blocked['candidates'] == []


def test_real_catalog_rejects_nemotron_for_multifile_vision_coding(tmp_path, monkeypatch):
    monkeypatch.delenv('WOS_PARENT_WORKER', raising=False)
    steps = [step(f'S{i}', work='draft', requires=['vision', 'multi-file'],
                  write_paths=[f'src/{i}.py', f'test/{i}.py']) for i in range(1, 4)]
    built = plan.build_plan({'steps': steps}, state_dir=tmp_path, root=WORKSPACE_ROOT, now=NOW)
    for planned in built['steps']:
        assert planned['route'] in {'sol', 'sonnet-agy', 'hydrogen', 'claude-medium'}
        assert planned['rejected']['nemotron'] == 'missing:code,multi-file,vision'
        assert planned['rejected']['nemotron-vl'] == 'missing:code,multi-file'


def test_coder_with_multiple_writes_requires_multifile_when_caps_are_declared(tmp_path):
    candidate = route('solo', 'ready', 'a', caps='code')
    task = step('A', write_paths=['one.py', 'two.py'])
    planned = make_plan(tmp_path, [candidate], task)['steps'][0]
    assert planned['reason'] == 'blocked: no eligible route (missing:multi-file)'


def test_ranked_proposal_uses_requested_axis_and_preserves_rejection_details():
    candidates = [route(name, name, name, caps='code,vision') for name in ('a', 'b', 'c', 'd')]
    candidates.append(route('cooling', 'cooling', 'e', caps='code,vision'))
    benchmarks = {name: {'code': 10 - i, 'terminal': i} for i, name in enumerate('abcd')}
    chosen, reason, top, rejected = plan.choose_ranked(
        step('A', axis='terminal', requires=['vision']), set(), candidates, benchmarks, set(),
        pools={'cooling': {'cooldown_until': '2026-12-16'}}, now=NOW,
    )
    assert chosen['worker'] == 'd'
    assert 'terminal 3' in reason
    assert reason == top[0]['why']
    assert [(r['worker'], r['pool'], r['level']) for r in top] == [(c, c, 'medium') for c in 'dcb']
    assert rejected == {'cooling': 'pool cooling'}


def test_gatherer_defaults_to_research_benchmark():
    candidates = [route(name, name, name, job='describe') for name in ('a', 'b')]
    benchmarks = {'a': {'research': 15}, 'b': {'research': 75}}
    chosen, reason, _, _ = plan.choose_ranked(step('A', role='gatherer'), set(), candidates, benchmarks, set())
    assert chosen['worker'] == 'b'
    assert 'research 75' in reason


def test_draft_prefers_medium_and_escalates_when_its_pool_is_cooling(tmp_path):
    medium = route('medium', 'medium-pool', 'a', caps='code,vision')
    high = {**route('neon', 'high-pool', 'b', caps='code,vision'), 'level': 'high'}
    task = step('A', work='draft', requires=['vision'])
    assert make_plan(tmp_path, [high, medium], task)['steps'][0]['route'] == 'medium'
    pool.save_pools({'medium-pool': {'cooldown_until': '2026-12-16'}}, tmp_path / 'pools.tsv')
    planned = make_plan(tmp_path, [high, medium], task)['steps'][0]
    assert planned['route'] == 'neon'
    assert '[ESCALATED medium->high; guard context/turns]' in planned['reason']
    assert 'neon 35-40 turn cap' in planned['reason']


def test_penalized_medium_escalates_to_priced_high_but_not_unreliable_high():
    medium = route('medium', 'medium-pool', 'a')
    high = {**route('high', 'high-pool', 'b'), 'level': 'high'}
    benchmarks = {'medium': {'cost_usd': '0.5'}, 'high': {'cost_usd': '1'}}
    args = step('A'), set(), [medium, high], benchmarks
    chosen, reason, _, _ = plan.choose_ranked(*args, set(), prefer_medium=True, penalties={'medium': 1})
    assert chosen == high
    assert 'ESCALATED medium->high' in reason
    chosen, _, _, rejected = plan.choose_ranked(*args, {'high'}, prefer_medium=True, penalties={'medium': 1})
    assert chosen == medium
    assert rejected == {'high': 'escalation requires a reliable route'}


def test_pin_is_persisted_and_visible_in_cli_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.delenv('WOS_PARENT_WORKER', raising=False)
    monkeypatch.setattr(plan.workers, 'catalog', lambda: [
        route('default', 'plain', 'a', caps='code,vision'), route('pinned', 'ready', 'b', caps='code,vision'),
    ])
    task = 'Check the visual result. ' + 'Keep the entire task description visible. ' * 4
    spec = {'steps': [dict(step('A', work='draft', requires=['vision'], pin='pinned', pin_reason='visual baseline'), task=task)]}
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps(spec), encoding='utf-8', newline='\n')
    assert plan.cli(['plan', str(path)], None, None, None) == 0
    (saved,) = (tmp_path / 'plans').glob('*.json')
    saved_plan = json.loads(saved.read_text(encoding='utf-8'))
    planned = saved_plan['steps'][0]
    assert planned['route'] == 'pinned'
    assert planned['reason'] == 'pinned (visual baseline)'
    assert planned['candidates'][0]['worker'] == 'pinned'
    default_output = plan.format_plan(saved_plan)
    assert task.strip() in default_output
    assert 'pinned (visual baseline)' in default_output
    lines = capsys.readouterr().out.splitlines()
    assert f'- A: {task.strip()}' in lines
    assert any(line.startswith('| A | coder |') for line in lines)
    assert '- A: pinned — pinned (visual baseline) · alts: default' in lines
    assert lines.index('### Tasks') < next(i for i, line in enumerate(lines) if line.startswith('| ID / Task |'))
    assert lines.index('### Routing notes') > next(i for i, line in enumerate(lines) if line.startswith('| A |'))


@pytest.mark.parametrize(('options', 'facts', 'why'), [
    ({'requires': ['vision']}, {}, 'missing:vision'),
    ({'sensitive': True}, {}, 'sensitive'),
    ({'write_paths': ['one.py']}, {'tools': 'none'}, 'missing:tools'),
])
def test_pin_honors_constraints_unless_explicitly_overridden(tmp_path, options, facts, why):
    candidates = [route('remote', 'ready', 'a', caps='code', **facts)]
    task = step('A', pin='remote', **options)
    with pytest.raises(ValueError, match=why):
        make_plan(tmp_path, candidates, task)
    planned = make_plan(tmp_path, candidates, dict(task, pin_override=True))['steps'][0]
    assert planned['route'] == 'remote'
    assert planned['reason'] == 'pinned (user choice)'
    with pytest.raises(ValueError, match='unknown pinned worker'):
        make_plan(tmp_path, candidates, dict(task, pin='unknown', pin_override=True))


def test_base_estimate_scales_with_read_and_write_scope_budget_and_requirements(tmp_path):
    candidate = route('writer', 'ready', 'a', caps='code,vision,multi-file')
    small, reads, writes, budget, heavy = make_plan(
        tmp_path, [candidate], step('small', write_paths=['one.py']),
        step('reads', write_paths=['two.py'], read_paths=['a.md', 'b.md']),
        step('writes', write_paths=['three.py', 'four.py']),
        step('budget', write_paths=['five.py'], budget_tokens=150000),
        step('heavy', write_paths=['six.py'], requires=['vision']),
    )['steps']
    for larger in (reads, writes, budget, heavy):
        assert larger['expect_tok'] > small['expect_tok']
        assert larger['expect_s'] > small['expect_s']

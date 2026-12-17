# Regression tests for contract validation, headerless guard, --validate, and /orchestrate size.
from __future__ import annotations

import json
import pathlib
import runpy
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[5]
sys.path[:0] = [str(ROOT / 'core/tools/delegate'), str(ROOT / 'core/tools')]
import delegation
import plan

ASK = runpy.run_path(str(ROOT / 'core/tools/delegate/ask'))
EMIT = 'core/run tools/delegate/ask run --task "..." --write ... --check "..." --emit'


def _never_call(*args, **kwargs):
    raise AssertionError('model caller must not be invoked on validation failure or --validate')


def test_headerless_coder_contract_fails_fast_without_calling_model(tmp_path, capsys):
    f = tmp_path / 'contrato.md'
    f.write_text('## Context\nEdit core/tools/delegate/plan.py\n', encoding='utf-8', newline='\n')
    code = ASK['main']([str(f), '--role', 'coder'], caller=_never_call, root=ROOT)
    err = capsys.readouterr().err
    assert code == 1
    assert 'frontmatter' in err.lower()
    assert '--emit' in err


def test_headerless_cue_fails_fast_even_without_coder_role(tmp_path, capsys):
    f = tmp_path / 'contrato.md'
    f.write_text('write_paths:\n  - a.py\nchecks:\n  - pytest\n', encoding='utf-8', newline='\n')
    code = ASK['main']([str(f)], caller=_never_call, root=ROOT)
    err = capsys.readouterr().err
    assert code == 1
    assert 'write_paths' in err


def test_raw_flag_allows_freeform_prompt_with_coder_role(tmp_path, monkeypatch):
    import pool
    monkeypatch.setattr(pool, 'active_pools', lambda *a, **k: set())
    called = []
    class FakeReply:
        worker, model, status, text = 'sol', 'gpt-6.2-sol', 'ok', 'done'
    def fake_call(worker, payload, role='-', *args, **kwargs):
        called.append((worker, role))
        return FakeReply()
    f = tmp_path / 'prompt.md'
    f.write_text('Explain what a closure is.', encoding='utf-8', newline='\n')
    code = ASK['main']([str(f), '--role', 'coder', '--only', 'sol', '--raw'], caller=fake_call, root=ROOT)
    assert code == 0
    assert called == [('sol', 'coder')]


def test_invalid_work_fails_in_validate_and_lists_valid_works(tmp_path, capsys):
    f = tmp_path / 'bad-work.md'
    f.write_text(
        '---\n'
        'goal: Test invalid work\n'
        'work: code\n'
        'role: coder\n'
        'return: answer\n'
        '---\n'
        '## Context\nCheck something.\n',
        encoding='utf-8',
        newline='\n',
    )
    code = ASK['main'](['--validate', str(f)], caller=_never_call, root=ROOT)
    err = capsys.readouterr().err
    assert code == 1
    assert "work 'code' is not in core/levels.txt" in err
    assert 'draft' in err and 'review' in err


def test_valid_contract_passes_validate_without_calling_model(tmp_path, capsys):
    f = tmp_path / 'good.md'
    f.write_text(
        '---\n'
        'goal: Valid answer contract\n'
        'work: draft\n'
        'role: coder\n'
        'return: answer\n'
        'read_paths:\n'
        '  - core/levels.txt\n'
        '---\n'
        '## Context\nSummarize levels.\n',
        encoding='utf-8',
        newline='\n',
    )
    code = ASK['main'](['--validate', str(f)], caller=_never_call, root=ROOT)
    out = capsys.readouterr().out
    assert code == 0
    assert 'ok: Valid answer contract (draft/coder, answer)' in out


def test_orchestrate_skill_did_not_grow():
    source = ROOT / 'core/skills/orchestrate.md'
    mirror = ROOT / '.agents/skills/orchestrate/SKILL.md'
    for skill in (source, mirror) if mirror.is_file() else (source,):
        assert len(skill.read_text(encoding='utf-8').splitlines()) <= 50


def _write_step(**fields):
    contract = delegation.render_contract({
        'goal': 'Write result', 'work': 'draft', 'role': 'coder', 'return': 'artifact',
        'write_paths': ['result.txt'], 'checks': ['test -f result.txt'], **fields,
    })
    return {'id': 'T1', 'role': 'coder', 'write_paths': ['result.txt'], 'contract': contract}


@pytest.mark.parametrize(('contract', 'detail'), [
    (None, 'write_paths require a contract'),
    ('', 'write_paths require a contract'),
    ('---\ninvalid: [\n---\n', 'expected'),
    ('---\n- invalid\n---\n', 'frontmatter must be a mapping'),
    ('## Context\nWrite result.\n', 'frontmatter'),
    ('missing.md', 'existing workspace .md file'),
])
def test_plan_cli_reports_actionable_contract_error(contract, detail, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    step = _write_step()
    if contract is None:
        del step['contract']
    else:
        step['contract'] = contract
    # A contract in the task field cannot stand in for the explicit contract.
    step['task'] = _write_step()['contract']
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'steps': [step]}), encoding='utf-8', newline='\n')
    with pytest.raises(SystemExit) as error:
        ASK['main'](['plan', str(spec)], caller=_never_call)
    assert error.value.code == 2
    err = capsys.readouterr().err
    assert 'T1: invalid write contract' in err and detail in err and EMIT in err
    assert not list((tmp_path / 'plans').glob('*.json'))


@pytest.mark.parametrize('checks', [[], [''], ['true', ' \t'], 'true', [17]])
def test_plan_and_saved_run_reject_unusable_checks(checks, tmp_path):
    step = _write_step(checks=checks)
    spec = {'steps': [step]}
    candidate = {'worker': 'writer', 'vendor': 'test', 'pool': 'test', 'level': 'medium'}
    opts = dict(root=tmp_path, state_dir=tmp_path, candidates=[candidate])
    with pytest.raises(ValueError, match='invalid write contract.*checks') as error:
        plan.build_plan(spec, require_contracts=True, **opts)
    assert EMIT in str(error.value)
    saved = plan.build_plan(spec, **opts)
    with pytest.raises(ValueError, match='invalid write contract.*checks') as error:
        plan.run_plan(saved['plan_id'], root=tmp_path, state_dir=tmp_path, runner=_never_call)
    assert EMIT in str(error.value)
    assert not (tmp_path / 'plan_runs.tsv').exists()


def test_saved_bare_write_cannot_run(tmp_path):
    step = _write_step()
    del step['contract']
    candidate = {'worker': 'writer', 'vendor': 'test', 'pool': 'test', 'level': 'medium'}
    saved = plan.build_plan({'steps': [step]}, root=tmp_path, state_dir=tmp_path, candidates=[candidate])
    with pytest.raises(ValueError, match='write_paths require a contract'):
        plan.run_plan(saved['plan_id'], root=tmp_path, state_dir=tmp_path, runner=_never_call)


@pytest.mark.parametrize('source', ['inline', 'file', 'outside', 'wrong-suffix'])
def test_plan_validates_contract_source_and_rechecks_file_at_run(source, tmp_path):
    root = tmp_path / 'work'
    root.mkdir()
    step = _write_step()
    if source != 'inline':
        path = root / ('contract.txt' if source == 'wrong-suffix' else 'contract.md')
        if source == 'outside':
            outside = tmp_path / 'outside.md'
            outside.write_text(step['contract'], encoding='utf-8', newline='\n')
            path.symlink_to(outside)
        else:
            path.write_text(step['contract'], encoding='utf-8', newline='\n')
        step['contract'] = path.name
    candidate = {'worker': 'writer', 'vendor': 'test', 'pool': 'test', 'level': 'medium'}
    opts = dict(root=root, state_dir=tmp_path)
    if source in ('outside', 'wrong-suffix'):
        with pytest.raises(ValueError, match='invalid write contract') as error:
            plan.build_plan({'steps': [step]}, candidates=[candidate], require_contracts=True, **opts)
        assert EMIT in str(error.value)
        return
    saved = plan.build_plan({'steps': [step]}, candidates=[candidate], require_contracts=True, **opts)
    plan_id = saved['plan_id']
    assert plan.run_plan(plan_id, dry_run=True, **opts)['status'] == 'dry-run'
    if source == 'file':
        path.write_text(_write_step(checks=[' '])['contract'], encoding='utf-8', newline='\n')
        with pytest.raises(ValueError, match='invalid write contract.*checks'):
            plan.run_plan(plan_id, runner=_never_call, **opts)
    else:
        assert plan.run_plan(plan_id, runner=lambda step, root: {'status': 'ok'}, **opts)['status'] == 'ok'


def test_detailed_table_groups_identical_notes_and_ends_with_reminder(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setattr(plan.workers, 'catalog', lambda: [
        {'worker': 'writer', 'vendor': 'test', 'pool': 'test', 'level': 'medium'},
    ])
    monkeypatch.setattr(plan.pool, 'benchmark_warnings', lambda *args: ['refresh benchmark'])
    spec = tmp_path / 'spec.json'
    steps = [dict(_write_step(), id=sid) for sid in ('S2b', 'S3', 'S4', 'S5')]
    for previous, step in zip(steps, steps[1:]):
        step['depends_on'] = [previous['id']]
    steps[-1]['pin'] = 'writer'
    spec.write_text(json.dumps({'steps': steps}), encoding='utf-8', newline='\n')
    assert ASK['main'](['plan', str(spec)], caller=_never_call) == 0
    lines = capsys.readouterr().out.splitlines()
    assert any(line.startswith('| S2b | coder | inline | writer (test) |') for line in lines)
    assert [line for line in lines if ' — medium level' in line] == [
        '- S2b, S3, S4: writer — medium level, reliable, coder job match, quota unmeasured',
    ]
    assert '- S5: writer — pinned (user choice)' in lines
    assert lines[-3:] == ['Warning: refresh benchmark', '',
                          'Note: print this table verbatim to the user (do not translate or alter columns).']

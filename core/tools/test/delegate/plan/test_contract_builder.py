# Tests deterministic contract builder (role, skills, verify/criteria/example, --emit).
import os
from pathlib import Path
import runpy
import subprocess

import pytest

import delegation
import plan
import plan_render
import workers
from conftest import WORKSPACE_ROOT
from produce_helpers import REPLY, root  # noqa: F401
from test_delegation import _tool
from test_plan_pool import make_plan, route, step

CHECK = '''printf '%s\\n' "resultado: válido"'''


def test_ask_plan_reprints_saved_table(tmp_path, monkeypatch, capsys):
    saved = make_plan(tmp_path, [route('sol', 'codex', 'openai')], step('A'))
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setattr(plan, 'build_plan', lambda *args, **kwargs: pytest.fail('rebuilt a saved plan'))
    assert _tool().main(['plan', saved['plan_id']]) == 0
    assert capsys.readouterr().out == plan_render.format_plan(saved, details=True) + '\n'


@pytest.mark.parametrize('fields,cached,shown', [({}, '', '75k'), (dict(budget_tokens=32000), '100000 0\n', '32k · orch ≥100k')])
@pytest.mark.parametrize('dry_run', [True, False])
def test_ask_run_prints_one_strip(tmp_path, monkeypatch, capsys, fields, cached, shown, dry_run):
    saved = make_plan(tmp_path, [route('sol', 'codex', 'openai', id='model')], step('A', **fields))
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_SESSION_ID', 'plan-ux-test')
    if cached:
        (tmp_path / 'statusline_plan-ux-test.txt').write_text(cached, encoding='utf-8', newline='\n')
    tool = _tool()
    monkeypatch.setattr(tool, 'run_step', lambda step, root: {'status': 'ok'})
    args = ['--dry-run'] if dry_run else []
    assert tool.main(['run', saved['plan_id'], *args]) == 0
    status = 'dry-run' if dry_run else 'ok'
    assert capsys.readouterr().out == f'{status}: A → sol/model · plan {saved["plan_id"]} · worker budget {shown}\n'


def test_render_contract_round_trips_yaml_scalars_and_lists():
    fields = {
        'goal': 'Check: YAML', 'role': 'coder', 'work': 'draft', 'return': 'artifact',
        'write_paths': ['result.txt'], 'checks': [CHECK], 'skills': ['orchestrate', 'caveman'],
        'criteria': ['Saída: "concisa"'], 'examples': ['docs/reference.md'], 'critic': 'always',
    }
    contract = delegation.render_contract(fields, '## Context\nKeep the original punctuation.')
    parsed = delegation.parse(contract)
    assert {key: parsed[key] for key in fields} == fields
    assert parsed['sections'] == {'Context': 'Keep the original punctuation.'}
    assert 'válido' in contract


def test_old_contracts_default_to_empty_lists():
    parsed = delegation.parse(delegation.render_contract({'goal': 'Read the context', 'criteria': None}))
    assert parsed['skills'] == parsed['criteria'] == parsed['examples'] == []


@pytest.mark.parametrize('kind', ['answer', 'artifact'])
def test_task_spec_passes_contract_options(kind, tmp_path):
    writes, checks = (['result.txt'], [CHECK]) if kind == 'artifact' else ([], [])
    spec = plan.task_spec('First line\nMore detail', role='reviewer', work='review', skills=['orchestrate'],
                          reads=['notes.md'], writes=writes, checks=checks, verify='never',
                          criteria=['Cite the notes'], examples=['docs/example.md'], sensitive=True)
    _, parsed, sensitive = plan.material(spec['steps'][0], tmp_path)
    assert spec['goal'] == 'First line'
    assert parsed['sections'] == {'Context': 'First line\nMore detail'}
    assert parsed['return'] == kind
    assert (parsed['role'], parsed['work'], parsed['critic']) == ('reviewer', 'review', 'never')
    assert parsed['skills'] == ['orchestrate']
    assert parsed['read_paths'] == ['notes.md']
    assert parsed['write_paths'] == writes and parsed['checks'] == checks
    assert parsed['criteria'] == ['Cite the notes']
    assert parsed['examples'] == ['docs/example.md']
    assert parsed['sensitive'] is sensitive is True


@pytest.mark.parametrize('kind', ['answer', 'artifact'])
def test_worker_prompt_keeps_role_skills_and_return_format_in_order(kind, root):
    first = root / 'core/skills/first.md'
    second = root / '.agents/skills/second/SKILL.md'
    for path, name in [(first, 'first'), (second, 'second')]:
        path.parent.mkdir(parents=True)
        path.write_text(f'---\nname: {name}\n---\nApply the {name} skill.\n', encoding='utf-8', newline='\n')
    writes, checks = (['result.txt'], ['test -f result.txt']) if kind == 'artifact' else ([], [])
    spec = plan.task_spec('Task context', skills=['first', 'second'], reads=['base.txt'], writes=writes,
                          checks=checks, criteria=['Use one sentence'], examples=['base.txt'])
    contract = spec['steps'][0]['contract']
    tool = runpy.run_path(str(WORKSPACE_ROOT / 'core/tools/delegate/ask'))
    prompts = []

    def call(worker, prompt, role, *, judge, cwd=None, write=False):
        prompts.append(prompt)
        assert role == 'coder' and judge(REPLY) == '-'
        if write:
            (Path(cwd) / 'result.txt').write_text('result\n', encoding='utf-8', newline='\n')
        return workers.Result(worker, 'm', 'ok', REPLY, 0.1)

    assert tool['contract_reply'](contract, [{'worker': 'fake', 'vendor': 'fake'}], str(root / 'answer.md'),
                                  call, root, sensitive=False) == 0
    (prompt,) = prompts
    assert prompt.startswith(tool['ROLES']['coder'] + '\n\nApply the first skill.\n\nApply the second skill.\n\n' +
                             delegation.RETURN_FORMAT)
    assert prompt.index(delegation.RETURN_FORMAT) < prompt.index('## Context\nTask context')
    assert '## Criteria\n- Use one sentence' in prompt
    assert '## Examples\nMirror these workspace-relative references.\n- base.txt' in prompt


def test_resolve_skill_supports_the_vendored_directory_layout(tmp_path):
    skill = tmp_path / 'core/skills/caveman/SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('Keep it brief.\n', encoding='utf-8', newline='\n')
    assert delegation.resolve_skill('caveman', tmp_path) == 'Keep it brief.'


@pytest.mark.parametrize('name', ['missing', '../outside'])
def test_resolve_skill_raises_for_an_invalid_name(tmp_path, name):
    with pytest.raises(ValueError, match='skill'):
        delegation.resolve_skill(name, tmp_path)


@pytest.mark.parametrize('kind', ['answer', 'artifact'])
def test_ask_run_emit_outputs_only_the_contract(tmp_path, kind):
    state = tmp_path / 'state'
    options = ['--write', 'result.txt', '--check', CHECK] if kind == 'artifact' else []
    finished = subprocess.run(
        ['core/run', 'tools/delegate/ask', 'run', '--task', 'Read: this', '--emit',
         '--role', 'reviewer', '--work', 'review', '--skill', 'orchestrate', '--skill', 'caveman',
         '--read', 'notes.md', '--verify', 'always', '--criteria', 'Be concise', '--example', 'sample.md',
         '--sensitive', *options],
        cwd=WORKSPACE_ROOT, env={**os.environ, 'WOS_DELEGATE_STATE': str(state)},
        check=True, capture_output=True, encoding='utf-8',
    )
    parsed = delegation.parse(finished.stdout)
    assert (parsed['goal'], parsed['return'], parsed['role'], parsed['work']) == ('Read: this', kind, 'reviewer', 'review')
    assert parsed['checks'] == ([CHECK] if kind == 'artifact' else [])
    assert parsed['skills'] == ['orchestrate', 'caveman']
    assert parsed['read_paths'] == ['notes.md']
    assert parsed['criteria'] == ['Be concise'] and parsed['examples'] == ['sample.md']
    assert parsed['critic'] == 'always' and parsed['sensitive'] is True
    assert finished.stderr == '' and not state.exists()

# Regression tests for contract validation, headerless guard, --validate, and /orchestrate size.
from __future__ import annotations

import pathlib
import runpy
import sys

ROOT = pathlib.Path(__file__).resolve().parents[5]
sys.path[:0] = [str(ROOT / 'core/tools/delegate'), str(ROOT / 'core/tools')]
ASK = runpy.run_path(str(ROOT / 'core/tools/delegate/ask'))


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


def test_raw_flag_allows_freeform_prompt_with_coder_role(tmp_path):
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
    skill = ROOT / '.agents/skills/orchestrate/SKILL.md'
    lines = skill.read_text(encoding='utf-8').splitlines()
    assert len(lines) <= 50

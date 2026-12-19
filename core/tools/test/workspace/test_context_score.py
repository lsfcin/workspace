# Grade recorded context peaks and report workers with missing measurements.
import json
import sys

import pytest

from conftest import WORKSPACE_ROOT
from test_roundup_plan_diff import _load_roundup

sys.path.insert(0, str(WORKSPACE_ROOT / 'core/tools/wos/close'))
import context_score  # noqa: E402


def write_records(path, *rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8', newline='\n')


def codex_rollout(path, sid, *inputs, parent=None):
    meta = {'type': 'session_meta', 'payload': {'id': sid, 'parent_thread_id': parent}}
    usage = [{'type': 'token_usage_record', 'payload': {'response_id': str(index), 'usage': {
        'input_tokens': tokens, 'cached_input_tokens': tokens - 1000, 'output_tokens': 30_000}}}
        for index, tokens in enumerate(inputs)]
    write_records(path, meta, *usage)


@pytest.mark.parametrize('peak,grade', [(5_000, 10), (60_000, 10), (70_000, 8.75), (80_000, 7.5),
                                        (100_000, 5), (120_000, 2.5), (140_000, 0), (150_000, 0)])
def test_grade_tracks_limits(peak, grade):
    assert context_score.grade(peak, context_score.load_limits()) == grade


def test_codex_report_scores_peak_and_only_descendants(tmp_path, monkeypatch):
    monkeypatch.setattr(context_score.session_turns, 'CODEX_ROOT', tmp_path)
    codex_rollout(tmp_path / 'rollout-main.jsonl', 'main', 80_000, 60_000)
    codex_rollout(tmp_path / 'rollout-child.jsonl', 'child', 60_000, 60_000, parent='main')
    codex_rollout(tmp_path / 'rollout-grandchild.jsonl', 'grandchild', 100_000, parent='child')
    codex_rollout(tmp_path / 'rollout-other.jsonl', 'other', 140_000, parent='unrelated')
    line = context_score.format_report('main', tmp_path, delegated=[120_000])
    assert line.startswith('[Context score] 6.67/10 · orchestrator 7.50/10 (peak 80,000 tok)')
    assert 'worker mean 5.83/10 (peak up to 120,000 tok; native 2/2, delegate 1/1)' in line
    partial = context_score.format_report('main', tmp_path, delegated=[None])
    assert partial.startswith('[Context score] incomplete')
    assert 'native 2/2, delegate 0/1' in partial


def test_missing_worker_peak_keeps_claude_score_incomplete(tmp_path, monkeypatch):
    monkeypatch.setattr(context_score.session_turns, 'CODEX_ROOT', tmp_path / 'codex')
    primary = tmp_path / 'main.jsonl'
    monkeypatch.setattr(context_score, 'transcript', lambda *args: primary)
    event = {'type': 'assistant', 'message': {'usage': {'input_tokens': 20_000,
              'cache_read_input_tokens': 80_000, 'output_tokens': 5_000}}}
    write_records(primary, event)
    assert context_score.format_report('main', tmp_path) == (
        '[Context score] orchestrator 5.00/10 (peak 100,000 tok) · no workers recorded')
    write_records(primary, event, {'toolUseResult': {'agentId': 'missing'}})
    write_records(tmp_path / 'main/subagents/agent-child.jsonl', dict(event, isSidechain=True))
    line = context_score.format_report('main', tmp_path)
    assert line.startswith('[Context score] incomplete · orchestrator 5.00/10')
    assert 'worker mean 5.00/10 (peak up to 100,000 tok; native 1/2, delegate 0/0)' in line


def test_roundup_includes_delegated_coverage(tmp_path, monkeypatch, capsys):
    import workers

    monkeypatch.setattr(context_score.session_turns, 'CODEX_ROOT', tmp_path)
    codex_rollout(tmp_path / 'rollout-main.jsonl', 'main', 80_000)
    monkeypatch.setattr(workers, 'delegated_contexts', lambda session: [60_000, None])
    _load_roundup(tmp_path, monkeypatch).context_report('main')
    line = capsys.readouterr().out
    assert line.startswith('[Context score] incomplete · orchestrator 7.50/10')
    assert 'native 0/0, delegate 1/2' in line

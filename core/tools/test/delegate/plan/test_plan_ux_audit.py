# test_plan_ux_audit.py — tests for compact <=8ch UX table, score auto-rating/penalties, and --waive.
import importlib.util
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

import plan
import plan_render
import score
from conftest import WORKSPACE_ROOT
from test_delegation import _tool
from test_plan_pool import make_plan, route, step


def test_compact_ux_table_formats_metrics_within_8_chars(tmp_path):
    candidates = [route('sol', 'codex', 'openai')]
    p = make_plan(tmp_path, candidates, step('A'), step('B', role='critic', depends_on=['A']))
    table = plan_render.format_plan(p)
    assert '| ID / Task | Role | Contract | Route (Pool) | ~Tok | ETA / Cap |' in table
    for line in table.splitlines()[3:]:
        cells = [c.strip() for c in line.strip('|').split('|')]
        assert len(cells[4]) <= 8
        assert len(cells[5]) <= 8


def test_score_auto_rate_and_choose_penalty(tmp_path):
    log = tmp_path / 'delegations.tsv'
    log.write_text(
        '2026-12-15T10:00\tdraft\tfail\tsol: check failed (exit 1): pytest\t10\t100\tgoal\n'
        '2026-12-15T10:01\tdraft\tok\thydrogen: ok on try 1\t5\t50\tgoal\n',
        encoding='utf-8', newline='\n',
    )
    assert score.auto_rate(log) == 2
    assert score.penalties(log) == {'sol': 1}
    candidates = [route('sol', 'codex', 'openai'), route('hydrogen', 'agy-gemini-flash', 'google')]
    p = make_plan(tmp_path, candidates, step('A'))
    assert p['steps'][0]['route'] == 'hydrogen'


def test_ask_waive_sets_zero_verdict(tmp_path, monkeypatch):
    log = tmp_path / 'delegations.tsv'
    log.write_text('2026-12-15T10:00\tdraft\tfail\tsol: timeout\t10\t100\tgoal\n', encoding='utf-8', newline='\n')
    tool = _tool()
    monkeypatch.setattr(tool.produce, 'RUNS', log)
    monkeypatch.setattr(sys, 'argv', ['ask', '--waive', 'last', 'expected-timeout'])
    assert tool.main() == 0
    assert '\t0\texpected-timeout' in log.read_text(encoding='utf-8')
    assert score.penalties(log) == {}


def test_auto_rate_skips_neutral_and_targets_matching_row(tmp_path):
    log = tmp_path / 'delegations.tsv'
    old = '2026-12-15T09:00\tdraft\tfail\tsol: timeout\t10\t100\told\n'
    quota_row = '2026-12-15T09:30\tdraft\tfail\tsol: timeout → glm: quota\t10\t100\tquota\n'
    new = '2026-12-15T10:00\tdraft\tok\thydrogen: ok on try 1\t5\t50\tnew\n'
    log.write_text(old + quota_row + new, encoding='utf-8', newline='\n')
    assert score.auto_rate(log, row='last', trail='hydrogen: ok on try 1') == 1
    lines = log.read_text(encoding='utf-8').splitlines()
    assert lines[0] == old.rstrip('\n')
    assert lines[1] == quota_row.rstrip('\n')
    assert lines[2].endswith('\t+1\tok on try 1')
    assert score.auto_rate(log) == 1  # rates only old; quota_row is not written as 0
    assert score.penalties(log) == {'sol': 2}


def test_auto_rate_uses_newest_unrated_match_before_row_target(tmp_path):
    log = tmp_path / 'delegations.tsv'
    trailer = b'\tdraft\tok\thydrogen: ok on try 1\t5\t50\tgoal'
    older = b'2026-12-15T09:00' + trailer
    newer = b'2026-12-15T09:30' + trailer
    manual = b'2026-12-15T10:00' + trailer + b'\t-1\tmanual verdict'
    log.write_bytes(older + b'\r\n' + newer + b'\r\n' + manual)
    assert score.auto_rate(log, row=1, trail='hydrogen: ok on\ttry 1') == 1
    assert log.read_bytes() == older + b'\r\n' + newer + b'\t+1\tok on try 1\r\n' + manual


def test_auto_rate_preserves_unratable_and_waived_rows_and_is_idempotent(tmp_path):
    log = tmp_path / 'delegations.tsv'
    untouched = (b'truncated\r\n'
                 b'time\tdraft\tfail\tbad route\t5\t50\tgoal\n'
                 b'time\tdraft\tfail\tsol: timeout\t5\t50\tgoal\t0\twaived\r\n')
    last = b'time\tdraft\tfail\tsol: timeout\t5\t50\tgoal'
    log.write_bytes(untouched + last)
    assert score.auto_rate(log, row='last') == 1
    assert score.auto_rate(log) == 0
    assert log.read_bytes() == untouched + last + b'\t-1\ttimeout'


def test_auto_rate_leaves_empty_logs_and_unmatched_targets_alone(tmp_path):
    log = tmp_path / 'delegations.tsv'
    assert score.auto_rate(log) == 0
    assert not log.exists()
    log.touch()
    assert score.auto_rate(log, row='last') == 0
    assert log.read_bytes() == b''

    original = b'time\tdraft\tok\tsol: ok\t5\t50\tgoal\n'
    log.write_bytes(original)
    assert score.auto_rate(log, row=0) == 0
    assert score.auto_rate(log, row=2) == 0
    assert score.auto_rate(log, row='last', trail='other: ok') == 0
    with pytest.raises(ValueError, match='row must be a line number or last'):
        score.auto_rate(log, row='bad')
    assert log.read_bytes() == original


def test_auto_rate_keeps_concurrent_append(tmp_path, monkeypatch):
    log = tmp_path / 'delegations.tsv'
    original = b'time\tdraft\tok\tsol: ok\t5\t50\tgoal\n'
    appended = b'next\tdraft\tfail\tsol: timeout\t5\t50\tgoal\n'
    log.write_bytes(original)
    read_lines = score._lines
    first_read = True

    def read_then_append(path):
        nonlocal first_read
        lines = read_lines(path)
        if first_read:
            first_read = False
            with path.open('ab') as stream:
                stream.write(appended)
        return lines

    monkeypatch.setattr(score, '_lines', read_then_append)
    assert score.auto_rate(log, row='last') == 0
    assert log.read_bytes() == original + appended


@pytest.fixture
def close_report(monkeypatch):
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    monkeypatch.setitem(sys.modules, 'feature_law', SimpleNamespace(is_enabled=lambda name: True))
    monkeypatch.setitem(sys.modules, 'hook_input', SimpleNamespace(
        parse_stdin=lambda: ({}, '', {}, 'sess-1', ''),
    ))
    spec = importlib.util.spec_from_file_location('close_report', WORKSPACE_ROOT / 'core/hooks/session/close-report.py')
    hook = importlib.util.module_from_spec(spec)
    original = sys.path.copy()
    spec.loader.exec_module(hook)
    assert sys.path == original
    return hook


@pytest.mark.parametrize(('kind', 'header', 'extra'), [
    ('ask', '', {'decision': 'block', 'reason': 'handoff'}),
    ('show', 'handoff\n', {}),
])
def test_close_report_includes_recent_scoreboard(tmp_path, monkeypatch, capsys, close_report, kind, header, extra):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    log = tmp_path / 'delegations.tsv'
    log.write_text('time\tdraft\tfail\tsol: timeout\t5\t50\tgoal\n'
                   + 'time\tdraft\tok\tsol: ok\t5\t50\tgoal\n' * 5, encoding='utf-8', newline='\n')
    monkeypatch.setitem(sys.modules, 'produce', SimpleNamespace(RUNS=log))

    def deliver(session_id):
        assert session_id == 'sess-1'
        sys.path.append(str(tmp_path))  # report and its dependencies can add their own paths
        return kind, 'handoff'

    monkeypatch.setitem(sys.modules, 'report', SimpleNamespace(deliver=deliver))
    original = sys.path.copy()
    assert close_report.main() == 0
    assert sys.path == original
    assert json.loads(capsys.readouterr().out) == {
        **extra, 'systemMessage': f'{header}[Orchestration Audit]\nsol  draft  n=5  net=+5',
    }


@pytest.mark.parametrize('stage', ['disabled', 'no-session', 'unarmed'])
def test_close_report_silent_until_armed(monkeypatch, capsys, close_report, stage):
    if stage == 'disabled':
        monkeypatch.setattr(sys.modules['feature_law'], 'is_enabled', lambda name: False)
        monkeypatch.setitem(sys.modules, 'hook_input', None)
    elif stage == 'no-session':
        monkeypatch.setattr(sys.modules['hook_input'], 'parse_stdin', lambda: ({}, '', {}, '', ''))
    report = SimpleNamespace(deliver=lambda session_id: None) if stage == 'unarmed' else None
    monkeypatch.setitem(sys.modules, 'report', report)
    monkeypatch.setattr(close_report, '_orchestration_audit', lambda *args: pytest.fail('ran audit'))
    original = sys.path.copy()
    assert close_report.main() == 0
    assert sys.path == original
    assert capsys.readouterr() == ('', '')


def test_close_report_requests_handoff_without_audit_data(tmp_path, monkeypatch, capsys, close_report):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setitem(sys.modules, 'produce', SimpleNamespace(RUNS=tmp_path / 'missing.tsv'))
    monkeypatch.setitem(sys.modules, 'report', SimpleNamespace(deliver=lambda sid: ('ask', 'handoff')))
    assert close_report.main() == 0
    assert json.loads(capsys.readouterr().out) == {'decision': 'block', 'reason': 'handoff'}


@pytest.mark.parametrize('error_type', [ImportError, RuntimeError])
def test_close_report_keeps_handoff_request_when_audit_fails(tmp_path, monkeypatch, capsys, close_report, error_type):
    def broken(**kwargs):
        sys.path.append(str(tmp_path))
        raise error_type('audit unavailable')

    monkeypatch.setattr(plan, 'diff_plan', broken)
    monkeypatch.setitem(sys.modules, 'report', SimpleNamespace(deliver=lambda sid: ('ask', 'handoff')))
    original = sys.path.copy()
    assert close_report.main() == 0
    assert sys.path == original
    assert json.loads(capsys.readouterr().out) == {
        'decision': 'block', 'reason': 'handoff',
        'systemMessage': '[Orchestration Audit] failed: audit unavailable',
    }


@pytest.mark.parametrize('stage', ['input', 'import', 'deliver'])
def test_close_report_surfaces_failures_without_blocking(tmp_path, monkeypatch, capsys, close_report, stage):
    def broken(*args):
        sys.path.append(str(tmp_path))
        raise subprocess.TimeoutExpired('report', 1)

    monkeypatch.setitem(sys.modules, 'report', None if stage == 'import' else SimpleNamespace(deliver=broken))
    if stage == 'input':
        monkeypatch.setattr(sys.modules['hook_input'], 'parse_stdin', broken)
    original = sys.path.copy()
    assert close_report.main() == 0
    assert sys.path == original
    out, err = capsys.readouterr()
    message = json.loads(out)
    assert list(message) == ['systemMessage']
    assert message['systemMessage'].startswith('close report failed: ')
    assert ('import of report halted' if stage == 'import' else 'timed out') in message['systemMessage']
    assert err == ''

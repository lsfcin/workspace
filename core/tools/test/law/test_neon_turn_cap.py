# Test Neon turn-count caps in context-meter.py and transcript.turn_summary().
import json

import file_law
import pytest

from test_context_meter import _planner_turn, _transcript, context_meter, transcript


@pytest.fixture
def neon_meter(tmp_path, monkeypatch):
    path = tmp_path / 'neon.jsonl'
    fires = tmp_path / 'fires.tsv'
    raw = {'transcript_path': str(path), 'session_id': 'test-neon'}
    monkeypatch.setenv('WOS_FIRES_PATH', str(fires))
    monkeypatch.delenv('AGY_MODEL', raising=False)
    monkeypatch.delenv('WOS_MODEL', raising=False)
    monkeypatch.setattr(context_meter, 'parse_stdin', lambda: (raw, '', {}, raw['session_id'], str(tmp_path)))
    monkeypatch.setattr(context_meter, 'session_state', lambda name: tmp_path / name)
    monkeypatch.setattr(context_meter.feature_law, 'is_enabled', lambda name: name == 'context-meter')
    monkeypatch.setattr(context_meter.notify, 'tell', lambda _text: None)

    def run(count, model='gemini-4-NeOn-high'):
        turns = (_planner_turn(i, 0, model=model) for i in range(count))
        path.write_text('\n'.join(turns) + '\n', encoding='utf-8', newline='\n')
        context_meter.main()

    return run, raw, fires


def test_neon_warns_and_records_once_per_level(neon_meter, capsys):
    run, raw, fires = neon_meter
    for count, level in ((34, ''), (35, 'warn'), (35, ''), (39, ''), (40, 'hard'), (40, ''), (41, '')):
        run(count)
        note = capsys.readouterr().out
        if level == 'warn':
            assert '35 turns' in note and 'Delegate' in note and 'cache reads' in note and '/roundup' in note
        elif level == 'hard':
            assert '40 turns' in note and 'Stop new work and run /roundup now' in note
        else:
            assert note == ''
    header, *rows = [line.split('\t') for line in fires.read_text(encoding='utf-8').splitlines()]
    assert header == ['ts', 'feature', 'session', 'kind', 'detail']
    assert all(row[0] for row in rows)
    assert [row[1:] for row in rows] == [
        ['context-meter', raw['session_id'], 'neon-turn-warn', '35'],
        ['context-meter', raw['session_id'], 'neon-turn-hard', '40'],
    ]
    raw['session_id'] = 'test-neon-other'
    run(40)
    assert '40 turns' in capsys.readouterr().out


def test_neon_limits_are_read_from_limits_env(neon_meter, tmp_path, monkeypatch, capsys):
    declared = context_meter.load_limits()
    assert (declared['NEON_TURN_WARN'], declared['NEON_TURN_HARD']) == (35, 40)
    limits = tmp_path / 'limits.env'
    limits.write_text('NEON_TURN_WARN=2\nNEON_TURN_HARD=4\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(file_law, 'LIMITS_FILE', limits)
    run, _, _ = neon_meter
    run(1)
    assert capsys.readouterr().out == ''
    run(2)
    assert '2 turns' in capsys.readouterr().out
    run(4)
    assert '4 turns' in capsys.readouterr().out


def test_non_neon_does_not_warn(neon_meter, monkeypatch, capsys):
    run, raw, fires = neon_meter
    monkeypatch.setenv('AGY_MODEL', 'neon')
    raw['model'] = 'neon'
    run(45, model='gemini-4-hydrogen')
    assert capsys.readouterr().out == ''
    assert not fires.exists()


@pytest.mark.parametrize('source', ['model', 'AGY_MODEL', 'WOS_MODEL'])
def test_neon_falls_back_to_payload_or_environment(neon_meter, monkeypatch, capsys, source):
    run, raw, _ = neon_meter
    if source == 'model':
        raw['model'] = 'Neon'
    else:
        monkeypatch.setenv(source, 'Neon')
    run(35, model='')
    assert '35 turns' in capsys.readouterr().out


def test_neon_warning_survives_telemetry_failure(neon_meter, monkeypatch, tmp_path, capsys):
    run, _, _ = neon_meter
    monkeypatch.setenv('WOS_FIRES_PATH', str(tmp_path))
    run(40)
    assert '40 turns' in capsys.readouterr().out


def test_turn_summary_handles_assistant_formats_and_malformed_records(tmp_path):
    claude = {'type': 'assistant', 'requestId': 'request', 'message': {'model': 'claude-sonnet'}}
    codex = {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'id': 'message'}}
    entries = [claude, claude, {**claude, 'requestId': 'sidechain', 'isSidechain': True},
               {'type': 'turn_context', 'payload': {'model': 'gpt-6-sol'}}, codex, codex,
               {'type': 'event_msg', 'payload': {'type': 'agent_message'}},
               {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user'}}]
    lines = ['"assistant"', '{"type":', _planner_turn(0, 0), *map(json.dumps, entries)]
    assert transcript.turn_summary(_transcript(tmp_path, lines)) == (3, 'gpt-6-sol')
    assert transcript.turn_summary(_transcript(tmp_path, lines[:2])) == (0, '')
    assert transcript.turn_summary(tmp_path / 'absent.jsonl') == (0, '')

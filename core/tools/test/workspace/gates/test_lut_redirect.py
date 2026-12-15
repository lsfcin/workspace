# PreToolUse LUT redirects are advisory and record only actual redirects.
import json
import subprocess
import sys

import pytest

from conftest import WORKSPACE_ROOT
from file_law import load_limits

HOOK = WORKSPACE_ROOT / 'core/hooks/checks/lut-redirect.py'
SESSION = 'lut-test'
HEADER = 'ts\tfeature\tsession\tkind\tdetail'


@pytest.fixture
def hook(tmp_path, monkeypatch):
    fires = tmp_path / 'telemetry' / 'fires.tsv'
    monkeypatch.setenv('WOS_FIRES_PATH', str(fires))
    for name in ('WOS_FEATURES_OFF', 'CLAUDE_TOOL_INPUT', 'CLAUDE_TOOL_NAME'):
        monkeypatch.delenv(name, raising=False)

    def run(tool_input, **extra):
        payload = {'cwd': str(WORKSPACE_ROOT), 'session_id': SESSION, 'tool_input': tool_input, **extra}
        done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                              capture_output=True, encoding='utf-8', timeout=10)
        assert done.returncode == 0 and done.stderr == ''
        if not done.stdout:
            return ''
        output = json.loads(done.stdout)['hookSpecificOutput']
        assert set(output) == {'hookEventName', 'additionalContext'}
        assert output['hookEventName'] == 'PreToolUse'
        note = output['additionalContext']
        assert 1 <= len(note.splitlines()) <= 2
        return note

    return run, fires


@pytest.mark.parametrize('command', [
    'rg needle', 'rg -n needle .', 'rg -g "*.py" -e needle ./core/', 'rtk proxy rg needle code',
    'rg --files .', f'rg needle "{WORKSPACE_ROOT}"', 'grep -r --include="*.py" needle core',
    'find -L . -name "*.py"', 'printf "text\n" && rg needle code | head -n 3',
])
def test_broad_search_redirects(hook, command):
    run, _ = hook
    assert 'core/run tools/wos/session/lut.py --lookup <term>' in run({'command': command})


@pytest.mark.parametrize('command', [
    'rg needle core/hooks/dispatch.py', 'rg -e needle -- core/hooks/dispatch.py', 'rg --files core/hooks/read',
    'grep -n needle ROADMAP.md', 'find core/hooks/read -name "*.py"', 'rg needle .wos/',
    'cat .wos/sym.tsv', 'core/run tools/wos/session/lut.py --lookup needle', 'core/run tools/wos/session/state',
    'printf "rg needle .\n"', 'printf "needle\n" | rg needle', 'head -n 1 ROADMAP.md',
    'tail -n 1 ROADMAP.md', 'cat ROADMAP.md | head -n 1',
])
def test_narrow_search_or_lookup_passes_through(hook, command):
    run, fires = hook
    assert run({'command': command}) == ''
    assert not fires.exists()


@pytest.mark.parametrize('command', ['cat ROADMAP.md', 'cat ROADMAP*.md', 'cat brain/INBOX.md',
                                    'head -n 2000 ISSUES.md', 'tail --lines=+1 ROADMAP.md'])
def test_full_planning_document_shell_dump_redirects(hook, command):
    run, _ = hook
    assert 'core/run tools/wos/session/state' in run({'command': command})


def write_lines(path, count):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('sample line\n' * count, encoding='utf-8', newline='\n')
    return path


def test_large_read_and_range_boundaries(hook, tmp_path):
    run, _ = hook
    cutoff = load_limits()['LUT_READ_LINES']
    assert cutoff == 250
    path = write_lines(tmp_path / 'large.txt', cutoff + 1)
    request = {'file_path': path.name}
    for read in ({}, {'offset': 1}, {'limit': ''}, {'offset': 1, 'limit': cutoff + 1},
                 {'StartLine': 1, 'EndLine': cutoff + 1}):
        note = run({**request, **read}, cwd=str(tmp_path))
        assert '.wos/doc.tsv' in note and 'line range' in note
    for read in ({'offset': 1, 'limit': cutoff}, {'StartLine': 2, 'EndLine': cutoff + 1},
                 {'EndLine': cutoff}):
        assert run({**request, **read}, cwd=str(tmp_path)) == ''
    write_lines(path, cutoff)
    assert run(request, cwd=str(tmp_path)) == ''


@pytest.mark.parametrize('name', ['ROADMAP.md', 'ROADMAP-workers.md', 'ISSUES.md', 'INBOX.md'])
def test_unbounded_planning_document_redirects_even_when_short(hook, tmp_path, name):
    run, _ = hook
    path = write_lines(tmp_path / name, 5)
    assert 'core/run tools/wos/session/state' in run({'file_path': str(path)})
    assert run({'file_path': str(path), 'StartLine': 2, 'EndLine': 3}) == ''


@pytest.mark.parametrize('name', ['SKILL.md', 'CONTEXT.md', 'SPECS.md', 'core/skills/guide.md',
                                  '.agents/skills/guide.md', 'scratch/notes.md', '.wos/doc.tsv'])
def test_exempt_files_pass_through(hook, tmp_path, name):
    run, fires = hook
    path = write_lines(tmp_path / name, load_limits()['LUT_READ_LINES'] + 1)
    assert run({'file_path': str(path)}) == ''
    assert not fires.exists()


def test_subagent_reads_are_exempt(hook, tmp_path):
    run, fires = hook
    path = write_lines(tmp_path / 'ROADMAP.md', 5)
    assert run({'file_path': str(path)}, agent_id='worker') == ''
    assert not fires.exists()
    assert 'line range' in run({'file_path': str(path)}, agent_type='worker')


def test_disabled_gate_passes_through(hook, monkeypatch):
    run, fires = hook
    monkeypatch.setenv('WOS_FEATURES_OFF', 'lut-redirect')
    assert run({'command': 'rg needle .'}) == ''
    assert run({'file_path': 'ROADMAP.md'}) == ''
    assert not fires.exists()


def test_flat_payload_uses_the_shared_parser(hook, monkeypatch):
    run, _ = hook
    monkeypatch.setenv('CLAUDE_TOOL_INPUT', json.dumps({'file_path': 'ROADMAP.md', 'session_id': SESSION}))
    assert 'core/run tools/wos/session/state' in run({})


def test_redirects_append_one_row_to_the_overridden_fires_log(hook):
    run, fires = hook
    assert run({'command': 'rg do-not-log-search-terms .'})
    assert not run({'command': 'rg needle core/hooks/dispatch.py'})
    assert run({'file_path': 'ROADMAP.md'})
    header, *rows = fires.read_text(encoding='utf-8').splitlines()
    assert header == HEADER
    assert [row.split('\t')[1:] for row in rows] == [
        ['lut-redirect', SESSION, 'shell', 'rg broad search'],
        ['lut-redirect', SESSION, 'read', 'ROADMAP.md'],
    ]
    assert all(row.split('\t')[0] for row in rows)

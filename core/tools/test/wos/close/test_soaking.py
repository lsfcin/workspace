# Test whether shipped ROADMAP items have fired across live sessions.
import runpy
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import agora
import pytest
import soaking
from conftest import WORKSPACE_ROOT

TOOLS = WORKSPACE_ROOT / 'core/tools/wos'


@pytest.fixture(autouse=True)
def fires(tmp_path, monkeypatch):
    path = tmp_path / 'telemetry' / 'fires.tsv'
    monkeypatch.setenv('WOS_FIRES_PATH', str(path))
    return path


def cli(tool, *args):
    return subprocess.run([sys.executable, str(TOOLS / tool), *map(str, args)],
                          capture_output=True, encoding='utf-8')


def test_register_creates_canonical_header_and_is_idempotent(tmp_path, fires):
    assert soaking.default_fires_path(tmp_path) == fires
    assert soaking.register('gate', 'check on boot', repo=tmp_path)
    assert not soaking.register('gate', 'replacement', repo=tmp_path)
    header, row = fires.read_bytes().decode('utf-8').splitlines(keepends=True)
    assert header == 'ts\tfeature\tsession\tkind\tdetail\n'
    assert row.split('\t')[1:] == ['gate', 'register', 'register', 'check on boot\n']


def test_concurrent_registration_and_fires_keep_one_header_and_every_event(tmp_path, fires):
    sessions = [f'session-{index}' for index in range(8)]
    with ThreadPoolExecutor(max_workers=4) as workers:
        assert sum(workers.map(soaking.register, ['gate'] * 8)) == 1
        list(workers.map(lambda session: soaking.record_fire('gate', session), sessions))

    assert len(fires.read_text(encoding='utf-8').splitlines()) == len(sessions) + 2
    assert soaking.audit(tmp_path)['gate'] == {
        'fires': len(sessions), 'sessions': len(sessions), 'status': 'graduated', 'detail': '',
    }


def test_zero_fires_are_dead_on_arrival(tmp_path):
    soaking.register('gate', 'check on boot')
    result = soaking.audit(tmp_path)
    assert result == {'gate': {'fires': 0, 'sessions': 0, 'status': 'dead', 'detail': 'check on boot'}}
    assert soaking.format_report(result) == ['DEAD-ON-ARRIVAL (0 fires): gate — check on boot']


def test_repeated_fires_from_one_session_cannot_graduate(tmp_path):
    soaking.register('gate')
    soaking.record_fire('gate', 'session-1', kind='shell')
    soaking.record_fire('gate', 'session-1', kind='read')
    result = soaking.audit(tmp_path)
    assert result['gate'] == {'fires': 2, 'sessions': 1, 'status': 'soaking', 'detail': ''}
    assert soaking.format_report(result) == ['SOAKING (1/2 sessions): gate']


def test_fires_from_two_sessions_graduate_even_if_the_first_precedes_registration(tmp_path):
    soaking.record_fire('gate', 'session-1')
    soaking.register('gate')
    soaking.record_fire('gate', 'session-2', kind='critic')
    result = soaking.audit(tmp_path)
    assert result['gate'] == {'fires': 2, 'sessions': 2, 'status': 'graduated', 'detail': ''}
    assert soaking.format_report(result) == ['GRADUATED (>=2 sessions, ready to leave ROADMAP): gate']
    assert soaking.audit(tmp_path, min_sessions=3)['gate']['status'] == 'soaking'


def test_only_real_fires_count_for_registered_or_roadmap_features(tmp_path):
    soaking.register('gate')
    for placeholder in ('', '-', 'register'):
        soaking.record_fire('gate', placeholder, kind='state')
    soaking.record_fire('unregistered', 'session-1')
    assert soaking.audit(tmp_path) == {'gate': {'fires': 0, 'sessions': 0, 'status': 'dead', 'detail': ''}}


def test_fire_fields_are_sanitized_and_explicit_path_wins(tmp_path, fires):
    path = tmp_path / 'explicit.tsv'
    soaking.record_fire('odd\ttag', 'session\n1', 'read\ttool', 'café\r\nline\tend', path=path)
    assert not fires.exists()
    header, row = path.read_bytes().decode('utf-8').splitlines(keepends=True)
    assert header == 'ts\tfeature\tsession\tkind\tdetail\n'
    assert row.split('\t')[1:] == ['odd tag', 'session 1', 'read tool', 'café  line end\n']


def test_appending_preserves_an_existing_final_row_without_a_newline(tmp_path, fires):
    soaking.register('gate')
    fires.write_text(fires.read_text(encoding='utf-8').rstrip('\n'), encoding='utf-8', newline='\n')
    soaking.record_fire('gate', 'session-1')

    assert len(fires.read_text(encoding='utf-8').splitlines()) == 3
    assert soaking.audit(tmp_path)['gate']['status'] == 'soaking'


def test_soaking_sections_include_both_roadmaps_and_keep_agora_valid(tmp_path):
    core = tmp_path / 'core'
    core.mkdir()
    (tmp_path / 'ROADMAP.md').write_text(
        '## Agora\n- [worker-check] next\n## Intent\n- [intent-tag]\n'
        '## Soaking\n**🟡 [root-check] Track root work**\n## Later\n- [later-tag]\n',
        encoding='utf-8', newline='\n')
    (core / 'ROADMAP-workers.md').write_text(
        '## Intent\n- [worker-intent]\n## Soaking  \n- **[worker-check] Track worker work**\n'
        '- [root-check] Also used here\n## Agora\n- [worker-agora]\n',
        encoding='utf-8', newline='\n')
    assert soaking.parse_soaking_tags(tmp_path) == ['root-check', 'worker-check']
    soaking.record_fire('worker-check', 'session-1', kind='lut')
    report = soaking.audit(tmp_path)
    assert set(report) == {'root-check', 'worker-check'}
    assert report['root-check']['status'] == 'dead'
    assert report['worker-check']['status'] == 'soaking'

    subprocess.run(['git', '-C', str(tmp_path), 'init', '-q'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'add', 'ROADMAP.md', 'core/ROADMAP-workers.md'], check=True)
    assert agora.agora(tmp_path) == ['- [worker-check] next']
    assert agora.problems(tmp_path) == []


def test_report_stays_within_twelve_lines(tmp_path):
    for index in range(14):
        soaking.register(f'gate-{index:02}')
    lines = soaking.format_report(soaking.audit(tmp_path))
    assert len(lines) <= 12
    assert lines[0].startswith('DEAD-ON-ARRIVAL (0 fires): gate-00')
    assert all(any(f'gate-{index:02}' in line for line in lines) for index in range(14))


def test_report_keeps_every_feature_with_many_distinct_session_counts():
    result = {
        f'gate-{index:02}': {'sessions': index, 'status': 'soaking', 'detail': ''}
        for index in range(1, 14)
    }
    result['ready'] = {'sessions': 14, 'status': 'graduated', 'detail': ''}
    lines = soaking.format_report(result, min_sessions=14)

    assert len(lines) <= 12
    assert all(f'SOAKING ({index}/14 sessions): gate-{index:02}' in '\n'.join(lines)
               for index in range(1, 14))
    assert any('GRADUATED (>=14 sessions, ready to leave ROADMAP): ready' in line for line in lines)


def test_strict_audit_only_fails_when_a_dead_item_exists(tmp_path):
    path = tmp_path / 'cli.tsv'
    args = ('--repo', tmp_path, '--fires', path)
    assert cli('close/soaking.py', *args, '--audit', '--strict').returncode == 0
    assert cli('close/soaking.py', *args, '--register', 'gate', '--detail', 'check on boot').returncode == 0
    assert cli('close/soaking.py', *args, '--audit').returncode == 0
    dead = cli('close/soaking.py', *args, '--audit', '--strict')
    assert dead.returncode == 1 and 'DEAD-ON-ARRIVAL' in dead.stdout
    fire = cli('close/soaking.py', *args, '--fire', 'gate', 'session-1', '--kind', 'lut')
    assert fire.returncode == 0, fire.stderr
    live = cli('close/soaking.py', *args, '--audit', '--strict')
    assert live.returncode == 0 and 'SOAKING (1/2 sessions)' in live.stdout


def test_live_omits_a_graduate_moved_out_of_soaking(tmp_path, fires):
    roadmap = tmp_path / 'ROADMAP.md'
    roadmap.write_text('## Soaking\n- [ready]\n', encoding='utf-8', newline='\n')
    soaking.register('ready')
    soaking.record_fire('ready', 'session-1')
    soaking.record_fire('ready', 'session-2')
    assert soaking.live(tmp_path, fires)['ready']['status'] == 'graduated'

    roadmap.write_text('## Done\n- [ready]\n', encoding='utf-8', newline='\n')
    assert soaking.audit(tmp_path, fires)['ready']['status'] == 'graduated'
    assert soaking.live(tmp_path, fires) == {}
    assert soaking.summary_line(tmp_path, fires) == 'none'


@pytest.mark.parametrize('tagged, graduated', [(False, 0), (True, 1)])
def test_state_summary_stays_in_the_boot_budget(tmp_path, fires, tagged, graduated):
    initial = cli('session/state', tmp_path)
    assert initial.returncode == 0, initial.stderr
    assert 'soaking/fires: none' in initial.stdout.splitlines()
    assert not fires.exists()

    for tag in ('dead', 'warming', 'ready'):
        soaking.register(tag)
    soaking.record_fire('warming', 'session-1', kind='state')
    soaking.record_fire('ready', 'session-1')
    soaking.record_fire('ready', 'session-2')
    if tagged:
        (tmp_path / 'ROADMAP.md').write_text('## Soaking\n- [ready]\n', encoding='utf-8', newline='\n')

    done = cli('session/state', tmp_path)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert f'soaking/fires: dead=1 soaking=1 graduated={graduated}' in lines
    assert 3 <= len(lines) <= 25


def test_roundup_reports_dead_items_without_blocking(tmp_path, fires, monkeypatch, capsys):
    script = str(TOOLS / 'roundup')
    monkeypatch.setattr(sys, 'argv', [script, '--session', ''])
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    monkeypatch.setattr(sys, 'dont_write_bytecode', True)
    main = runpy.run_path(script)['main']
    monkeypatch.setitem(main.__globals__, 'ROOT', tmp_path)
    monkeypatch.setitem(main.__globals__, 'arm_report', lambda session: None)
    assert main() == 0
    assert 'DEAD-ON-ARRIVAL' not in capsys.readouterr().out

    (tmp_path / 'ROADMAP.md').write_text('## Soaking\n- [gate]\n', encoding='utf-8', newline='\n')
    assert main() == 0
    output = capsys.readouterr().out
    assert 'roundup: this session holds no repo' in output
    assert 'DEAD-ON-ARRIVAL (0 fires): gate' in output
    assert not fires.exists()

    fires.mkdir(parents=True)
    assert main() == 0
    assert capsys.readouterr().out.splitlines() == ['roundup: this session holds no repo']

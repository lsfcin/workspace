# PreToolUse delegation banner: routing, context bands, and session throttling.
import datetime as dt
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import WORKSPACE_ROOT
from file_law import load_limits
from pool import RUNS

HOOKS = WORKSPACE_ROOT / 'core/hooks'
PLAN = '20261218-120000-abc1234567'
SESSION = 'banner-test'
LIMITS = load_limits()
WARN, LOUD = LIMITS['CTX_WARN'], LIMITS['CTX_LOUD']


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_FEATURES_OFF', 'branch-lock')
    for name in ('CLAUDE_TOOL_INPUT', 'CLAUDE_TOOL_NAME', 'WOS_GATES_TABLE'):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def save_plan(state, plan_id=PLAN, **fields):
    directory = state / 'plans'
    directory.mkdir(exist_ok=True)
    plan = {
        'plan_id': plan_id,
        'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'steps': [
            {'id': 's1', 'kind': 'worker', 'role': 'coder', 'route': 'sol', 'model': 'model', 'depends_on': []},
            {'id': 's2', 'kind': 'worker', 'role': 'coder', 'route': 'hydrogen', 'depends_on': []},
        ],
        **fields,
    }
    (directory / f'{plan_id}.json').write_text(json.dumps(plan), encoding='utf-8', newline='\n')


def transcript(state, tokens):
    path = state / 'transcript.jsonl'
    usage = {'input_tokens': tokens - 10, 'cache_read_input_tokens': 10}
    record = {'type': 'assistant', 'message': {'usage': usage}}
    path.write_text(json.dumps(record) + '\n', encoding='utf-8', newline='\n')
    return str(path)


def run(tool='Agent', args=None, *, session=SESSION, hook='dispatch.py', **fields):
    payload = {
        'cwd': str(WORKSPACE_ROOT), 'session_id': session, 'tool_name': tool,
        'tool_input': {'prompt': 'do work'} if args is None else args, **fields,
    }
    done = subprocess.run([sys.executable, str(HOOKS / hook)], input=json.dumps(payload),
                          capture_output=True, encoding='utf-8', timeout=10)
    assert (done.returncode, done.stderr) == (0, '')
    if not done.stdout:
        return ''
    result = json.loads(done.stdout)
    assert set(result) == {'hookSpecificOutput'}
    output = result['hookSpecificOutput']
    assert set(output) == {'hookEventName', 'additionalContext'}
    assert output['hookEventName'] == 'PreToolUse'
    return output['additionalContext']


@pytest.mark.parametrize('tool,args', [
    ('Agent', {'prompt': 'do work'}),
    ('Task', {'description': 'do work'}),
    ('Bash', {'command': f'core/run tools/delegate/ask run {PLAN}'}),
    ('Bash', {'command': 'core/run tools/delegate/ask run --task "do work"'}),
    ('Bash', {'command': 'core/run tools/delegate/ask --only sol -'}),
])
def test_delegation_banner(state, tool, args):
    save_plan(state, session_id=SESSION)
    said = run(tool, args, transcript_path=transcript(state, WARN))
    assert said == (f'[orchestrate-reminder] s1 → sol/model · plan {PLAN} '
                    f'· worker budget 75k · orch ≥{WARN // 1000}k')


def test_throttle_tracks_session_plan_step_and_context_band(state):
    save_plan(state)
    assert 's1 →' in run(transcript_path=transcript(state, WARN))
    assert run('Task', transcript_path=transcript(state, WARN + 1)) == ''
    assert f'orch ≥{LOUD // 1000}k' in run(transcript_path=transcript(state, LOUD))
    assert run(transcript_path=transcript(state, LOUD + 1)) == ''
    assert f'orch ≥{WARN // 1000}k' in run(transcript_path=transcript(state, WARN))

    row = {'plan_id': PLAN, 'step_id': 's1', 'role': 'coder', 'route': 'sol', 'status': 'ok'}
    runs = '\t'.join(RUNS) + '\n' + '\t'.join(row.get(field, '-') for field in RUNS) + '\n'
    (state / 'plan_runs.tsv').write_text(runs, encoding='utf-8', newline='\n')
    args = {'transcript_path': transcript(state, WARN)}
    assert 's2 →' in run(**args)
    assert run(**args) == ''
    assert 's2 →' in run(session='another-session', **args)

    newer = '20261218-120001-abc1234567'
    save_plan(state, newer)
    assert f'plan {newer}' in run(**args)


@pytest.mark.parametrize('prefix', ['', 'core/run tools/delegate/ask read old; '])
def test_explicit_run_uses_its_own_saved_plan_and_step(state, prefix):
    save_plan(state, session_id=SESSION)
    save_plan(state, '20261218-120001-abc1234567', session_id=SESSION)
    args = {'command': f'{prefix}core/run tools/delegate/ask run {PLAN} s2'}
    said = run('Bash', args, transcript_path=transcript(state, WARN))
    assert f's2 → hydrogen · plan {PLAN}' in said


def test_native_delegation_skips_non_workers_and_unready_steps(state):
    save_plan(state, session_id=SESSION, steps=[
        {'id': 'human', 'kind': 'human', 'route': 'human'},
        {'id': 'unrouted', 'kind': 'worker', 'route': '-'},
        {'id': 'blocked', 'kind': 'worker', 'route': 'sol', 'depends_on': ['human']},
        {'id': 'ready', 'kind': 'worker', 'route': 'hydrogen'},
    ])
    assert 'ready → hydrogen' in run()


def test_parallel_calls_share_the_marker(state):
    save_plan(state)
    path = transcript(state, WARN)
    with ThreadPoolExecutor(max_workers=4) as executor:
        calls = [executor.submit(run, transcript_path=path) for _ in range(4)]
    banners = [message for call in calls if (message := call.result())]
    assert len(banners) == 1 and f'plan {PLAN}' in banners[0]


def test_dispatch_merges_the_banner_with_other_context(state, monkeypatch):
    save_plan(state)
    second = state / 'info.py'
    second.write_text('print("Other context")\n', encoding='utf-8', newline='\n')
    table = state / 'gates.txt'
    banner_gate = 'checks/orchestrate-reminder.py\tinforms\torchestrate-reminder'
    table.write_text(f'pre\tsubagent\t10\t{banner_gate}\npre\tsubagent\t20\t{second}\tinforms\n',
                     encoding='utf-8', newline='\n')
    monkeypatch.setenv('WOS_GATES_TABLE', str(table))
    said = run(transcript_path=transcript(state, WARN))
    assert len(said.splitlines()) == 2
    assert said.startswith('[orchestrate-reminder] ') and said.endswith('\nOther context')


def test_no_saved_plan_passes_even_with_waiver(state):
    hook = 'checks/orchestrate-reminder.py'
    args = {'command': f'core/run tools/delegate/ask run {PLAN}'}
    assert run(hook=hook) == ''
    assert run('Bash', args) == ''
    (state / f'plan_waiver_{SESSION}.txt').write_text('waived\n', encoding='utf-8', newline='\n')
    assert run() == ''
    assert not list(state.glob('orch_banner_*'))


def test_broken_and_foreign_plans_stay_silent(state, monkeypatch):
    monkeypatch.setenv('WOS_FEATURES_OFF', 'branch-lock,plan-gate')
    save_plan(state, session_id='another-session')
    save_plan(state, 'broken-step', steps=[{'id': 's1', 'route': ['sol']}])
    (state / 'plans/broken.json').write_text('{', encoding='utf-8', newline='\n')
    assert run() == ''


def test_unavailable_context_and_broken_marker(state):
    save_plan(state, session_id=SESSION)
    marker = state / f'orch_banner_{SESSION}.txt'
    marker.write_bytes(b'\xff')
    path = state / 'transcript.jsonl'
    path.write_text('{"type":"event_msg","payload":null}\n', encoding='utf-8', newline='\n')
    assert 'orch unknown' in run(transcript_path=str(path))
    assert run(transcript_path=str(path)) == ''


def test_statusline_context_is_used_when_the_transcript_is_unavailable(state):
    save_plan(state)
    cache = state / f'statusline_{SESSION}.txt'
    cache.write_text(f'{WARN - 1} 0\n', encoding='utf-8', newline='\n')
    assert f'orch <{WARN // 1000}k' in run()


@pytest.mark.parametrize('command', [
    'echo tools/delegate/ask',
    'core/run tools/delegate/ask plan spec.json',
    f'core/run tools/delegate/ask run {PLAN} --dry-run',
    'core/run tools/delegate/ask --list',
    'core/run tools/delegate/ask --validate -',
    'core/run tools/delegate/ask --help',
    'core/run tools/delegate/ask run --help',
    'core/run tools/delegate/ask read old',
    'core/run tools/delegate/ask prompt.md',
])
def test_shell_calls_without_a_worker_are_silent(state, command):
    save_plan(state, session_id=SESSION)
    assert run('Bash', {'command': command}) == ''
    assert not list(state.glob('orch_banner_*'))

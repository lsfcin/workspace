# PreToolUse plan-gate: blocks delegate/ask and native subagents without a recent active plan or waiver; ask read passes.
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import dispatch
from conftest import WORKSPACE_ROOT
from hook_input import capability

DISPATCH = WORKSPACE_ROOT / 'core/hooks/dispatch.py'
HOOK = WORKSPACE_ROOT / 'core/hooks/checks/plan-gate.py'
CODEX_POLICY = WORKSPACE_ROOT / 'core/hooks/codex/policy.py'
AGY_POLICY = WORKSPACE_ROOT / 'core/hooks/antigravity/antigravity_policy.py'
SESSION = 'plan-gate-test'


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_plan(state: Path, plan_id: str = '20261215-120000-abc1234567', step_id: str = 's1', age_h: float = 0) -> None:
    plans = state / 'plans'
    plans.mkdir(parents=True, exist_ok=True)
    plan = {
        'plan_id': plan_id,
        'created_at': (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=age_h)).isoformat(),
        'steps': [{'id': step_id, 'kind': 'worker', 'role': 'coder'}],
    }
    (plans / f'{plan_id}.json').write_text(json.dumps(plan), encoding='utf-8', newline='\n')


def _write_run(state: Path, plan_id: str, step_id: str, status: str) -> None:
    runs = state / 'plan_runs.tsv'
    header = 'plan_id\tstep_id\trole\troute\tpool\texpect_s\tactual_s\texpect_tok\tactual_tok\tstatus\tretries\tcritic_verdict\tts\n'
    row = f'{plan_id}\t{step_id}\tcoder\tsol\tcodex\t60\t10\t1000\t500\t{status}\t0\t-\t2026-12-15T12:01:00+00:00\n'
    if not runs.exists():
        runs.write_text(header + row, encoding='utf-8', newline='\n')
    else:
        with runs.open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(row)


@pytest.fixture
def env(tmp_path, monkeypatch):
    state = tmp_path / 'state'
    state.mkdir()
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(state))
    monkeypatch.setenv('WOS_SESSION_STATE', str(state))
    monkeypatch.setenv('WOS_FEATURES_OFF', 'branch-lock')
    for name in ('CLAUDE_TOOL_INPUT', 'CLAUDE_TOOL_NAME'):
        monkeypatch.delenv(name, raising=False)
    return state


def _run_dispatch(tool_name: str, tool_input: dict) -> subprocess.CompletedProcess:
    payload = {'cwd': str(WORKSPACE_ROOT), 'session_id': SESSION, 'tool_name': tool_name, 'tool_input': tool_input}
    return subprocess.run([sys.executable, str(DISPATCH)], input=json.dumps(payload),
                          capture_output=True, encoding='utf-8', timeout=10)


def _run_hook(tool_name: str, tool_input: dict) -> subprocess.CompletedProcess:
    payload = {'cwd': str(WORKSPACE_ROOT), 'session_id': SESSION, 'tool_name': tool_name, 'tool_input': tool_input}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                          capture_output=True, encoding='utf-8', timeout=10)


@pytest.mark.parametrize('tool_name,tool_input', [
    ('Bash', {'command': 'core/run tools/delegate/ask prompt.md'}),
    ('Bash', {'command': 'python3 core/tools/delegate/ask --only codex -'}),
])
def test_blocks_delegate_ask_without_plan(env, tool_name, tool_input):
    done = _run_dispatch(tool_name, tool_input)
    assert done.returncode == 2
    assert 'PLAN GATE' in done.stderr


@pytest.mark.parametrize('run', [_run_hook, _run_dispatch])
@pytest.mark.parametrize('tool_name,tool_input', [
    ('Agent', {'prompt': 'do work'}),
    ('Task', {'description': 'do work'}),
    ('invoke_subagent', {'TypeName': 'research'}),
    ('spawn_agent', {'prompt': 'do work'}),
    ('run_workflow', {'Description': 'x'}),
    ('swarm', {'action': 'add', 'name': 'w1'}),
    (' AGENT ', {'prompt': 'case insensitive'}),
    (' SWARM ', {'action': ' ADD ', 'name': 'w1'}),
    ('', {'subagent_type': 'research'}),
])
def test_blocks_native_subagents_without_plan(env, run, tool_name, tool_input):
    assert capability(tool_name, tool_input) == 'subagent'
    done = run(tool_name, tool_input)
    assert done.returncode == 2
    assert 'PLAN GATE' in done.stderr
    assert 'ask read' in done.stderr
    assert 'ask plan' in done.stderr


def test_dispatch_table_routes_pre_subagent_to_plan_gate():
    gates = dispatch.load_table(DISPATCH.with_name('gates.txt'))
    assert ('checks/plan-gate.py', 'blocks', 'plan-gate') in gates['pre', 'subagent']


def test_active_plan_or_waiver_allows_native_subagents(env):
    _write_plan(env, 'p1', 's1')
    assert _run_dispatch('Agent', {'prompt': 'do work'}).returncode == 0
    _write_run(env, 'p1', 's1', 'ok')
    assert _run_dispatch('Agent', {'prompt': 'do work'}).returncode == 2
    waive = subprocess.run([sys.executable, str(HOOK), '--waive', SESSION],
                           capture_output=True, encoding='utf-8', timeout=10)
    assert waive.returncode == 0
    assert _run_dispatch('swarm', {'action': 'add', 'name': 'w1'}).returncode == 0


def test_hook_allows_ask_read_and_blocks_ask_prompt_directly(env):
    assert _run_hook('Bash', {'command': 'core/run tools/delegate/ask read "survey auth"'}).returncode == 0
    assert _run_hook('Bash', {'command': 'core/run tools/delegate/ask prompt.md'}).returncode == 2


@pytest.mark.parametrize('tool_name,tool_input', [
    ('Bash', {'command': 'core/run tools/delegate/ask plan spec.json'}),
    ('Bash', {'command': 'core/run tools/delegate/ask read "find callers"'}),
    ('Bash', {'command': 'core/run tools/delegate/ask read --role critic --work review "check diff"'}),
    ('Bash', {'command': 'core/run tools/delegate/ask run 20261215-120000-abc1234567'}),
    ('Bash', {'command': 'core/run tools/delegate/ask run --task "fix it" --role coder'}),
    ('Bash', {'command': 'core/run tools/delegate/ask --list'}),
    ('Bash', {'command': 'core/run tools/delegate/ask --quota'}),
    ('Bash', {'command': 'core/run tools/delegate/ask --waive 1'}),
    ('Bash', {'command': 'ls -la'}),
    ('Grep', {'pattern': 'plan-gate'}),
    ('send_input', {'id': 'worker', 'prompt': 'continue'}),
])
def test_allows_plan_commands_and_unrelated_tools(env, tool_name, tool_input):
    done = _run_dispatch(tool_name, tool_input)
    assert done.returncode == 0


ASK = {'command': 'core/run tools/delegate/ask prompt.md'}


def test_active_plan_allows_and_finished_plan_blocks(env):
    _write_plan(env, 'p1', 's1')
    assert _run_dispatch('Bash', ASK).returncode == 0
    _write_run(env, 'p1', 's1', 'ok')
    assert _run_dispatch('Bash', ASK).returncode == 2


@pytest.mark.parametrize(('age_h', 'code'), [(11, 0), (13, 2), (24 * 14, 2)])
def test_only_a_recent_plan_unlocks_the_gate(env, age_h, code):
    _write_plan(env, 'p1', 's1', age_h=age_h)
    assert _run_dispatch('Bash', ASK).returncode == code


def test_a_plan_stamped_for_this_session_unlocks_whatever_its_age(env):
    _write_plan(env, 'p1', 's1', age_h=48)
    path = env / 'plans' / 'p1.json'
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'session_id': SESSION}), encoding='utf-8', newline='\n')
    assert _run_dispatch('Bash', ASK).returncode == 0
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'session_id': 'other'}), encoding='utf-8', newline='\n')
    assert _run_dispatch('Bash', ASK).returncode == 2


def test_waivers_unlock_gate(env):
    _write_plan(env, 'p1', 's1')
    _write_run(env, 'p1', 's1', 'waived')
    assert _run_dispatch('Bash', ASK).returncode == 0

    (env / 'plans' / 'p1.json').unlink()
    (env / 'plan_runs.tsv').unlink()
    assert _run_dispatch('Bash', ASK).returncode == 2
    waive = subprocess.run([sys.executable, str(HOOK), '--waive', SESSION],
                           capture_output=True, encoding='utf-8', timeout=10)
    assert waive.returncode == 0
    assert _run_dispatch('Bash', ASK).returncode == 0


def test_disabled_feature_passes_through(env, monkeypatch):
    monkeypatch.setenv('WOS_FEATURES_OFF', 'plan-gate,branch-lock')
    assert _run_dispatch('Bash', ASK).returncode == 0


@pytest.mark.parametrize('action', ['status', 'models', ''])
def test_swarm_calls_without_worker_creation_bypass_plan_gate(env, action):
    args = {'action': action}
    assert capability('swarm', args) == 'other'
    assert _run_hook('swarm', args).returncode == 0
    assert _run_dispatch('swarm', args).returncode == 0
    agy = _load_module('antigravity_policy_test', AGY_POLICY)
    assert agy.pre_tool({'name': 'swarm', 'args': args}, SESSION)['decision'] == 'allow'


def test_generic_tool_payloads_keep_their_capabilities():
    assert capability('unknown', {'command': 'ls', 'subagent_type': 'research'}) == 'shell'
    assert capability('unknown', {'path': 'file', 'content': 'new'}) == 'write'
    assert capability('unknown', {'path': 'file'}) == 'read'
    assert capability('unknown', {'action': 'add', 'prompt': 'text'}) == 'other'


@pytest.mark.parametrize('name,args', [
    ('invoke_subagent', {'TypeName': 'research'}),
    ('swarm', {'action': 'add', 'name': 'w1'}),
    ('run_workflow', {'Description': 'x'}),
])
def test_antigravity_shim_gates_native_subagents(env, name, args):
    agy = _load_module('antigravity_policy_test', AGY_POLICY)
    call = {'name': name, 'args': args}
    decision = agy.pre_tool(call, SESSION)
    assert decision['decision'] == 'deny'
    assert 'PLAN GATE' in decision['reason']
    _write_plan(env, 'p1', 's1')
    assert agy.pre_tool(call, SESSION)['decision'] == 'allow'


@pytest.mark.parametrize('tool_name,tool_input', [('spawn_agent', {'prompt': 'do work'}), ('Bash', ASK)])
def test_codex_shim_enforces_plan_gate(env, tool_name, tool_input):
    def run():
        payload = {'hook_event_name': 'PreToolUse', 'session_id': SESSION,
                   'cwd': str(WORKSPACE_ROOT), 'tool_name': tool_name, 'tool_input': tool_input}
        return subprocess.run([sys.executable, str(CODEX_POLICY)], input=json.dumps(payload),
                              capture_output=True, encoding='utf-8', timeout=10)

    done = run()
    assert done.returncode == 2 and 'PLAN GATE' in done.stderr
    _write_plan(env, 'p1', 's1')
    assert run().returncode == 0

def test_orchestrate_reminder_speaks_once_at_12_and_24(env):
    said = []
    for _ in range(26):
        done = _run_dispatch_post('Bash', {'command': 'ls'})
        assert done.returncode == 0
        said.append('orchestrate-reminder' in done.stdout)
    assert [i + 1 for i, hit in enumerate(said) if hit] == [12, 24]

def _run_dispatch_post(tool_name: str, tool_input: dict) -> subprocess.CompletedProcess:
    payload = {'cwd': str(WORKSPACE_ROOT), 'session_id': SESSION, 'hook_event_name': 'PostToolUse', 'tool_name': tool_name, 'tool_input': tool_input}
    return subprocess.run([sys.executable, str(DISPATCH)], input=json.dumps(payload), capture_output=True, encoding='utf-8', timeout=10)

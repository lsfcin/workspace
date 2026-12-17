# Copilot PreToolUse shim plan-gate tests for subagent and command capability ordering.
import json
import os
import subprocess
import sys

import pytest

from conftest import WORKSPACE_ROOT
from hook_input import capability
from test_plan_gate import ASK, _write_plan, _write_run, env  # noqa: F401

COPILOT_PRE_TOOL = WORKSPACE_ROOT / 'core/hooks/copilot/copilot-pre-tool.py'


def _run_copilot(tool_name: str, tool_input: dict) -> subprocess.CompletedProcess:
    payload = {'cwd': str(WORKSPACE_ROOT), 'tool_name': tool_name, 'tool_input': tool_input}
    return subprocess.run([sys.executable, str(COPILOT_PRE_TOOL)], input=json.dumps(payload),
                          capture_output=True, encoding='utf-8', timeout=10)


@pytest.mark.parametrize('tool_name,tool_input', [
    ('runSubagent', {'prompt': 'do work'}),
    ('runSubagent', {'files': ['one.md', 'two.md'], 'command': 'ls'}),
    ('subagent', {'subagent_type': 'research'}),
    ('subagent', {'subagent_type': 'research', 'filePath': 'one.md'}),
])
def test_copilot_shim_enforces_plan_gate_for_subagents(env, tool_name, tool_input):
    done = _run_copilot(tool_name, tool_input)
    assert done.returncode == 2
    assert f'{tool_name} blocked' in done.stderr and 'PLAN GATE' in done.stderr

    _write_plan(env, 'p1', 's1')
    assert _run_copilot(tool_name, tool_input).returncode == 0
    _write_run(env, 'p1', 's1', 'ok')
    assert _run_copilot(tool_name, tool_input).returncode == 2

    (env / f'plan_waiver_copilot{os.getpid()}.txt').write_text('waived\n', encoding='utf-8', newline='\n')
    assert _run_copilot(tool_name, tool_input).returncode == 0


def test_copilot_shim_keeps_command_ahead_of_subagent_type(env):
    args = {'command': 'ls -la', 'subagent_type': 'research'}
    assert capability('unknown', args) == 'shell'
    assert _run_copilot('unknown', args).returncode == 0

    done = _run_copilot('unknown', {**args, **ASK})
    assert done.returncode == 2
    assert 'delegate/ask blocked' in done.stderr and 'PLAN GATE' in done.stderr

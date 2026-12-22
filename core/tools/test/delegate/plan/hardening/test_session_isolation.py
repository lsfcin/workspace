# Plans from concurrent sessions stay apart.
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import WORKSPACE_ROOT

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3] / 'delegate'))

import plan  # noqa: E402
import plan_ops  # noqa: E402

KEYS = plan_ops.SESSION_ENV


def _save(state, pid, session):
    (state / 'plans').mkdir(parents=True, exist_ok=True)
    plan = {'plan_id': pid, 'created_at': '2026-01-01T00:00:00+00:00', 'steps': []}
    if session:
        plan['session_id'] = session
    with (state / 'plans' / f'{pid}.json').open('w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(plan))


def test_load_plan_picks_own_session(tmp_path, monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    _save(tmp_path, '2-b', 'other')
    _save(tmp_path, '1-a', 'mine')
    assert plan_ops.load_plan(tmp_path, None, 'mine')['plan_id'] == '1-a'
    monkeypatch.setenv('WOS_SESSION_ID', 'mine')
    assert plan_ops.load_plan(tmp_path, None)['plan_id'] == '1-a'
    assert plan_ops.load_plan(tmp_path, '2-b')['plan_id'] == '2-b'


def test_load_plan_without_session_requires_plan_id(tmp_path, monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    _save(tmp_path, '2-b', 'other')
    _save(tmp_path, '1-a', None)
    assert plan_ops.load_plan(tmp_path, None) is None
    assert plan_ops.load_plan(tmp_path, '1-a')['plan_id'] == '1-a'


@pytest.mark.parametrize('marker, expected', [
    (None, 'agy'), ('CLAUDE_CODE_SESSION_ID', 'nested'), ('CODEX_THREAD_ID', 'nested'),
])
def test_load_plan_uses_nested_session_before_agy(tmp_path, monkeypatch, marker, expected):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('ANTIGRAVITY_CONVERSATION_ID', 'agy')
    if marker:
        monkeypatch.setenv(marker, 'nested')
    _save(tmp_path, '2-agy', 'agy')
    _save(tmp_path, '1-nested', 'nested')
    assert plan_ops.load_plan(tmp_path, None)['session_id'] == expected


@pytest.mark.parametrize('args', [('plan', '--diff'), ('plan',), ('run', '--dry-run')])
def test_cli_without_session_requires_explicit_plan_id(tmp_path, monkeypatch, args):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    _save(tmp_path, 'foreign', 'other')
    ask = WORKSPACE_ROOT / 'core/tools/delegate/ask'
    result = subprocess.run([sys.executable, str(ask), *args], capture_output=True,
                            encoding='utf-8', check=False)
    assert result.returncode == 2
    assert 'no session ID; pass an explicit plan_id' in result.stderr
    assert not result.stdout


def test_cli_implicit_actions_use_the_current_session(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_SESSION_ID', 'mine')
    _save(tmp_path, 'foreign', 'other')
    saved = plan.build_plan({'goal': 'own plan', 'steps': [{'id': 'own', 'kind': 'deterministic'}]},
                            state_dir=tmp_path, candidates=[])
    for args, expected in [(('plan',), saved['plan_id']), (('plan', '--diff'), 'skipped=1 (own)'),
                           (('run', '--dry-run'), 'dry-run: own')]:
        assert plan.cli(args, None, {'coder': ''}, None) == 0
        assert expected in capsys.readouterr().out

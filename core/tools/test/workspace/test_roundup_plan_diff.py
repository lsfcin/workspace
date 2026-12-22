# Test roundup plan-diff calibration and orphan/temp cleanup.
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import WORKSPACE_ROOT


def _load_roundup(tmp_path: Path, monkeypatch):
    monkeypatch.setenv('WOS_STATE_DIR', str(tmp_path / 'state'))
    monkeypatch.setenv('WOS_FIRES_PATH', str(tmp_path / 'fires.tsv'))
    loader = importlib.machinery.SourceFileLoader('wos_roundup_test', str(WORKSPACE_ROOT / 'core/tools/wos/roundup'))
    spec = importlib.util.spec_from_loader('wos_roundup_test', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_plan_diff_prints_compact_summary_and_records_fire(tmp_path, monkeypatch, capsys):
    mod = _load_roundup(tmp_path, monkeypatch)
    ask_path = tmp_path / 'core/tools/delegate/ask'
    ask_path.parent.mkdir(parents=True, exist_ok=True)
    ask_path.write_text('# stub\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(mod, 'ROOT', tmp_path)

    seen_calls = []

    def fake_run(argv, **kwargs):
        seen_calls.append((argv, kwargs['env']))
        stdout = '\n'.join(f'plan-line-{i}' for i in range(15))
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr='')

    monkeypatch.setattr(mod.subprocess, 'run', fake_run)
    mod.plan_diff('test-sess')

    [(argv, env)] = seen_calls
    assert argv[1:] == [str(ask_path), 'plan', '--diff', '--apply-calibration']
    assert env['WOS_SESSION_ID'] == 'test-sess'
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == '[Plan diff]'
    assert len(lines) == 13  # header + max 12 lines
    assert lines[-1] == 'plan-line-11'

    fires = (tmp_path / 'fires.tsv').read_text(encoding='utf-8')
    assert '\tplan-diff\ttest-sess\tfire\t12L\n' in fires


@pytest.mark.parametrize('options, inherited, expected', [
    ([], None, None), ([], 'from-env', 'from-env'), (['--session=explicit'], 'from-env', 'explicit'),
    (['--session', 'explicit'], None, 'explicit'),
])
def test_roundup_plan_diff_session_does_not_come_from_lock_default(tmp_path, monkeypatch, options, inherited, expected):
    mod = _load_roundup(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, 'argv', [str(WORKSPACE_ROOT / 'core/tools/wos/roundup'), *options])
    monkeypatch.setattr(mod, 'ROOT', tmp_path)
    monkeypatch.setattr(mod.lock, 'env_session', lambda: 'from-ancestor')
    monkeypatch.setattr(mod.lock, 'held_by', lambda session: [])
    for name in ('arm_report', 'context_report', 'cleanup', 'soaking_report'):
        monkeypatch.setattr(mod, name, lambda *args: None)
    ask_path = tmp_path / 'core/tools/delegate/ask'
    ask_path.parent.mkdir(parents=True)
    ask_path.write_text('# stub\n', encoding='utf-8', newline='\n')
    if inherited:
        monkeypatch.setenv('WOS_SESSION_ID', inherited)
    else:
        monkeypatch.delenv('WOS_SESSION_ID', raising=False)
    seen = []

    def fake_run(argv, *, env, **kwargs):
        seen.append(inherited if env is None else env.get('WOS_SESSION_ID'))
        return subprocess.CompletedProcess(argv, 1, stdout='', stderr='')

    monkeypatch.setattr(mod.subprocess, 'run', fake_run)
    assert mod.main() == 0
    assert seen == [expected]


def test_plan_diff_handles_empty_nonzero_and_missing_gracefully(tmp_path, monkeypatch, capsys):
    mod = _load_roundup(tmp_path, monkeypatch)
    monkeypatch.setattr(mod, 'ROOT', tmp_path)

    # Missing ask script
    mod.plan_diff('sess-missing')
    assert capsys.readouterr().out == ''

    ask_path = tmp_path / 'core/tools/delegate/ask'
    ask_path.parent.mkdir(parents=True, exist_ok=True)
    ask_path.write_text('# stub\n', encoding='utf-8', newline='\n')

    # Non-zero exit (e.g. ask does not support plan yet)
    monkeypatch.setattr(mod.subprocess, 'run',
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 2, stdout='err', stderr='bad'))
    mod.plan_diff('sess-nz')
    assert capsys.readouterr().out == ''

    # Empty stdout
    monkeypatch.setattr(mod.subprocess, 'run',
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, stdout='  \n', stderr=''))
    mod.plan_diff('sess-empty')
    assert capsys.readouterr().out == ''

    # Subprocess error
    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd='ask', timeout=15)

    monkeypatch.setattr(mod.subprocess, 'run', boom)
    mod.plan_diff('sess-err')
    assert capsys.readouterr().out == ''
    assert not (tmp_path / 'fires.tsv').exists()


def test_cleanup_invokes_reap_and_session_prune_safely(tmp_path, monkeypatch, capsys):
    mod = _load_roundup(tmp_path, monkeypatch)
    sess_dir = tmp_path / 'core/tools/wos/session'
    sess_dir.mkdir(parents=True, exist_ok=True)
    reap_path = sess_dir / 'reap'
    reap_path.write_text('# stub\n', encoding='utf-8', newline='\n')
    (sess_dir / 'session-prune').write_text('def sweep():\n    return (3, 1024)\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(mod, 'ROOT', tmp_path)

    seen = []

    def fake_run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(
            argv, 0, stdout='freed 2 processes · 42.0 MB RSS estimated · removed 1 dead locks\n', stderr=''
        )

    monkeypatch.setattr(mod.subprocess, 'run', fake_run)
    mod.cleanup()

    assert seen and seen[0][1:] == [str(reap_path), '--kill-orphans']
    out = capsys.readouterr().out.strip()
    assert out.startswith('[Cleanup] ')
    assert '\n' not in out
    assert 'freed 2 processes' in out
    assert 'pruned 3 temp/agent files' in out


def test_cleanup_silent_when_nothing_freed_and_never_fails_on_error(tmp_path, monkeypatch, capsys):
    mod = _load_roundup(tmp_path, monkeypatch)
    sess_dir = tmp_path / 'core/tools/wos/session'
    sess_dir.mkdir(parents=True, exist_ok=True)
    (sess_dir / 'reap').write_text('# stub\n', encoding='utf-8', newline='\n')
    prune_path = sess_dir / 'session-prune'
    prune_path.write_text('def sweep():\n    return (0, 0)\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(mod, 'ROOT', tmp_path)

    monkeypatch.setattr(
        mod.subprocess, 'run',
        lambda argv, **kw: subprocess.CompletedProcess(
            argv, 0, stdout='freed 0 processes · 0.0 MB RSS estimated · removed 0 dead locks\n', stderr=''
        ),
    )
    mod.cleanup()
    assert capsys.readouterr().out == ''

    # Errors in both reap and session-prune must never fail roundup
    def boom(*args, **kwargs):
        raise OSError('proc unavailable')

    monkeypatch.setattr(mod.subprocess, 'run', boom)
    prune_path.write_text('def sweep():\n    raise RuntimeError("boom")\n', encoding='utf-8', newline='\n')
    mod.cleanup()
    assert capsys.readouterr().out == ''


def test_skills_reference_ask_plan_diff():
    orchestrate = (WORKSPACE_ROOT / 'core/skills/orchestrate.md').read_text(encoding='utf-8')
    roundup = (WORKSPACE_ROOT / 'core/skills/roundup.md').read_text(encoding='utf-8')
    assert 'ask plan --diff' in orchestrate
    assert 'ask plan --diff' in roundup
    assert 'Orchestration Audit' in roundup


def test_stop_hook_appends_plan_diff_to_armed_report(tmp_path, monkeypatch):
    monkeypatch.setenv('WOS_STATE_DIR', str(tmp_path))
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.delenv('CLAUDE_TOOL_INPUT', raising=False)
    monkeypatch.setenv('WOS_SESSION_ID', 'other-session')
    monkeypatch.delenv('WOS_FEATURES_OFF', raising=False)
    plans = tmp_path / 'plans'
    plans.mkdir()
    (plans / 'fixture.json').write_text(json.dumps({
        'plan_id': 'fixture', 'created_at': '2026-12-15T00:00:00Z', 'session_id': 'stop-test',
        'steps': [{'id': 'S1', 'kind': 'deterministic'}],
    }), encoding='utf-8', newline='\n')
    marker = tmp_path / 'close-stop-test.json'
    marker.write_text(json.dumps({
        'agent': 'claude', 'repos': ['pending-test-handoff'], 'asked': False,
    }), encoding='utf-8', newline='\n')

    hook = WORKSPACE_ROOT / 'core/hooks/session/close-report.py'
    done = subprocess.run(
        [sys.executable, '-I', str(hook)], cwd=tmp_path,
        input=json.dumps({'session_id': 'stop-test', 'cwd': str(tmp_path)}),
        capture_output=True, encoding='utf-8', timeout=10, check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr == ''
    payload = json.loads(done.stdout)
    assert payload['decision'] == 'block'
    assert 'pending-test-handoff' in payload['reason']
    assert payload['systemMessage'].splitlines()[:2] == [
        '[Orchestration Audit]',
        'planned=1 executed=0 · skipped=1 (S1) · unplanned=0 · ETA drift p50/p80 - · retries=0 failures=0 critic_rejections=0',
    ]
    assert json.loads(marker.read_text(encoding='utf-8'))['asked'] is True
    assert not (tmp_path / 'plan_calibration.tsv').exists()

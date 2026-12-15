# Test roundup plan-diff calibration and orphan/temp cleanup.
import importlib.machinery
import importlib.util
import subprocess
from pathlib import Path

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
        seen_calls.append(argv)
        stdout = '\n'.join(f'plan-line-{i}' for i in range(15))
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr='')

    monkeypatch.setattr(mod.subprocess, 'run', fake_run)
    mod.plan_diff('test-sess')

    assert seen_calls and seen_calls[0][1:] == [str(ask_path), 'plan', '--diff', '--apply-calibration']
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == '[Plan diff]'
    assert len(lines) == 13  # header + max 12 lines
    assert lines[-1] == 'plan-line-11'

    fires = (tmp_path / 'fires.tsv').read_text(encoding='utf-8')
    assert '\tplan-diff\ttest-sess\tfire\t12L\n' in fires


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

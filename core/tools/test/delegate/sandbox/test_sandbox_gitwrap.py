# Sandbox copy's git wrapper must satisfy the branch lock; the real tree must not be loosened.
import importlib.util
import os
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'core' / 'tools' / 'delegate'))
import sandbox  # noqa: E402


def _gate():
    spec = importlib.util.spec_from_file_location('lock_gate_t', ROOT / 'core/hooks/git/lock-gate.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake_copy(tmp_path):
    d = tmp_path / 'copy' / 'core' / 'hooks' / 'git'
    d.mkdir(parents=True)
    g = d / 'git'
    g.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8', newline='\n')
    g.chmod(0o755)
    return tmp_path / 'copy', d


def test_worker_env_prepends_copy_wrapper(tmp_path, monkeypatch):
    copy, d = _fake_copy(tmp_path)
    monkeypatch.setenv('PATH', '/usr/bin')
    with sandbox.worker_env(copy):
        assert os.environ['PATH'].split(os.pathsep)[0] == str(d)
        assert os.environ['WOS_SANDBOX'] == '1'
    assert os.environ['PATH'] == '/usr/bin'


def test_check_environment_carries_wrapper(tmp_path, monkeypatch):
    copy, d = _fake_copy(tmp_path)
    monkeypatch.setenv('PATH', '/usr/bin')
    assert sandbox.environment(copy)['PATH'].split(os.pathsep)[0] == str(d)


def test_gate_accepts_sandbox_wrapper(tmp_path, monkeypatch):
    copy, d = _fake_copy(tmp_path)
    gate = _gate()
    monkeypatch.setenv('PATH', f'{d}{os.pathsep}/usr/bin')
    monkeypatch.setenv('WOS_SANDBOX', '1')
    assert gate.wrapped()


def test_gate_refuses_without_sandbox_flag(tmp_path, monkeypatch):
    copy, d = _fake_copy(tmp_path)
    gate = _gate()
    monkeypatch.setenv('PATH', f'{d}{os.pathsep}/usr/bin')
    monkeypatch.delenv('WOS_SANDBOX', raising=False)
    assert not gate.wrapped()


def test_gate_refuses_plain_git_in_sandbox(monkeypatch):
    gate = _gate()
    real = shutil.which('git')
    if not real or pathlib.Path(real).resolve().parts[-4:] == ('core', 'hooks', 'git', 'git'):
        return
    monkeypatch.setenv('PATH', str(pathlib.Path(real).parent))
    monkeypatch.setenv('WOS_SANDBOX', '1')
    assert not gate.wrapped()

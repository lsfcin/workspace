# Unit tests for session pruning, orphan reaping, drafts, and Downloads cleanup.
import importlib.util
import json
import os
import signal
import subprocess
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import active_workers
from conftest import HOOKS, TOOLS

NOW, DAY = 2_000_000_000, 86_400

def load(name, path):
    spec = importlib.util.spec_from_loader(name, SourceFileLoader(name, str(path)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def aged(base, name, days, data=None):
    path = base / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        path.mkdir()
    else:
        path.write_text(data, encoding='utf-8', newline='\n')
    os.utime(path, (NOW - days * DAY,) * 2)
    return path

@pytest.fixture
def cleanup(tmp_path, monkeypatch):
    home, state, temp, scratch = (tmp_path / name for name in ('home', 'state', 'temp', 'scratch'))
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('WOS_SESSION_STATE', str(state))
    reap = load('cleanup_reap', TOOLS / 'wos/session/reap')
    prune = load('cleanup_prune', HOOKS / 'session/session-prune.py')
    monkeypatch.setattr(prune, 'scratch_root', lambda tree=False: scratch)
    monkeypatch.setattr(prune, 'system_temp', lambda: temp)
    monkeypatch.setattr(prune, '_reaper', lambda: reap)
    monkeypatch.setattr(reap, 'os', SimpleNamespace(**vars(os)))
    monkeypatch.setattr(active_workers, 'os', reap.os)

    def inspect(pid, sig):
        assert sig == 0
        if error := {80: ProcessLookupError(), 81: PermissionError()}.get(pid):
            raise error
    reap.os.kill = Mock(side_effect=inspect)
    return home, state, temp, scratch, prune, reap

@pytest.mark.parametrize('package', ['app-server-daemon', 'standalone'])
def test_release_sweep_spares_current_even_if_old(cleanup, package):
    home, state, _, _, prune, _ = cleanup
    package = home / '.codex/packages' / package
    keep, old, new = (aged(package, f'releases/{name}/bin', days, data).parent for name, days, data in
                      (('live', 9, 'live'), ('unused', 2, 'obsolete'), ('new', 0.5, 'new')))
    for folder, days in ((keep, 9), (old, 2), (new, 0.5)):
        os.utime(folder, (NOW - days * DAY,) * 2)
    (package / 'current').symlink_to('releases/live')
    (package / 'releases/alias').symlink_to(new, target_is_directory=True)
    assert prune.sweep(NOW, home=home, state_dir=state) == len('obsolete')
    assert not old.exists() and new.is_dir() and (package / 'releases/alias').is_symlink()
    assert (package / 'current').resolve(strict=True) == keep

def test_sweep_ages_and_scope(cleanup, monkeypatch, capsys):
    home, state, temp, scratch, prune, _ = cleanup
    gemini = home / '.gemini/antigravity-cli/brain'
    remove = [aged(home, '.cache/codex-runtimes/codex-runtime-install-old', 2),
        aged(home, '.claude/jobs/old.json', 8, 'job'),
        aged(gemini, 'task/scratch/old.txt', 8, 'scratch'), aged(gemini, 'empty/scratch', 8),
        aged(state, 'active_workers/dead.lock', 0, '{"pid":80,"start_time":400}'),
        aged(state, 'plans/obsolete.json', 15, 'plan'),
        aged(state, 'turn_old', 3, 'marker'),
        aged(temp, 'dead-run', 2, 'temp'), aged(scratch, 'old-scratch', 2, 'scratch')]
    keep = [aged(home, '.cache/codex-runtimes/codex-runtime-install-new', 1),
        aged(home, '.cache/codex-runtimes/runtime', 8),
        aged(home, '.claude/jobs/new.json', 7, 'job'),
        aged(gemini, 'task/scratch/recent.txt', 7, 'scratch'),
        aged(gemini, 'task/conversations/old.json', 20, 'record'),
        aged(gemini, 'task/scratch/logs/session.log', 20, 'log'),
        aged(gemini, 'task/scratch/transcript.jsonl', 20, 'log'),
        aged(gemini, 'task/scratch/artifacts/page', 20, 'artifact'),
        aged(state, 'active_workers/live.json', 20, '{"pid":82}'),
        aged(state, 'active_workers/unknown.json', 20, '{"pid":81}'),
        aged(state, 'active_workers/invalid.json', 20, '{"pid":0}'),
        aged(state, 'plans/active.json', 14, 'plan'),
        aged(state, 'plans/ordinary.txt', 20, 'note'), aged(state, 'turn_new', 2, 'marker')]
    for root in (temp, scratch, state):
        fresh = aged(root, 'turn_old_tree/sub/deep/writing', 0, 'keep')
        keep.append(fresh)
        for folder in (fresh.parent, fresh.parent.parent, root / 'turn_old_tree'):
            os.utime(folder, (NOW - 3 * DAY,) * 2)
    expected = sum(path.stat().st_size for path in remove if path.is_file())
    ubuntu = load('cleanup_ubuntu', TOOLS / 'disk/ubuntu')
    monkeypatch.setattr(ubuntu, '_prune', lambda: prune)
    monkeypatch.setattr(ubuntu, 'TEMP', temp)
    monkeypatch.setattr(ubuntu, 'SAFE', ())
    monkeypatch.setattr(ubuntu, 'time', SimpleNamespace(time=lambda: NOW))
    assert ubuntu.main(['clean', '--dry-run']) == 0
    preview = capsys.readouterr().out
    assert f'{expected:,} logical bytes' in preview and all(str(path) in preview for path in remove)
    assert all(path.exists() for path in remove)
    assert ubuntu.main(['clean']) == 0 and f'{expected:,} logical bytes' in capsys.readouterr().out
    assert not any(path.exists() for path in remove) and all(path.exists() for path in keep)
    assert prune.sweep(NOW, home=home, state_dir=state) == 0
    monkeypatch.setattr(prune, 'sweep', Mock(side_effect=RuntimeError('temporary failure')))
    assert prune.main() == 0

@pytest.fixture
def processes(tmp_path, cleanup, monkeypatch):
    _, state, _, _, _, reap = cleanup
    proc, uptime = tmp_path / 'proc', 200_000
    monkeypatch.setattr(reap, 'PROC', proc)
    monkeypatch.setattr(reap, 'time', SimpleNamespace(time=lambda: NOW, sleep=Mock()))
    reap.os.getpid = lambda: 10
    reap.os.getpgrp = lambda: 12
    reap.os.sysconf = {'SC_CLK_TCK': 100, 'SC_PAGE_SIZE': 4096}.__getitem__
    aged(proc, 'uptime', 0, str(uptime))

    def process(pid, ppid=1, pgid=None, tty=0, hours=30, name='codex', args=None, status='S'):
        fields = [status, str(ppid), str(pgid or pid), '0', str(tty), *['0'] * 14,
                  str(int((uptime - hours * 3600) * 100)), '0', '256']
        aged(proc, f'{pid}/stat', 0, f'{pid} ({name}) ' + ' '.join(fields))
        aged(proc, f'{pid}/cmdline', 0, args or (name + '\0'))

    for pid, parent in ((10, 11), (11, 1), (12, 1), (20, 1)):
        process(pid, ppid=parent)
    for pid, tty, hours in ((21, 34817, 24), (22, 34818, 2)):
        process(pid, tty=tty, hours=hours)
    process(23, ppid=22, name='node', args='node\0/bin/gemini\0')
    process(24, ppid=100, pgid=70, name='helper ) with spaces')
    process(25, ppid=100, pgid=70, tty=34819)
    process(26, status='Z')
    process(27, name='codex-helper')
    process(82, ppid=100, name='worker-guard')
    lock = aged(state, 'active_workers/dead.json', 0, '{"pid":80,"pgid":70}')
    aged(state, 'active_workers/registered.json', 0, '{"pid":82,"start_time":9200000}')
    return reap, lock, process

def test_reap_modes_and_protection(processes, monkeypatch, capsys):
    reap, lock, process = processes
    assert {p.pid: p.kind for p in reap.scan_processes()} == {
        20: 'orphan', 21: 'stale-tty', 22: 'active', 23: 'active', 24: 'orphan', 25: 'orphan', 82: 'active',
    }
    sent = []

    def send(fd, sig):
        sent.append((fd, sig))
        if fd == 24 and sig == signal.SIGTERM:
            process(24, ppid=100, pgid=70, tty=34818, name='helper ) with spaces')

    reap.os.pidfd_open = Mock(side_effect=int)
    reap.os.close = Mock()
    monkeypatch.setattr(reap, '_exited', lambda fd: (fd, signal.SIGKILL) in sent)
    monkeypatch.setattr(reap.signal, 'pidfd_send_signal', send, raising=False)
    assert reap.reap_orphans(lock.parent.parent, dry_run=True) == (2, 2, 1, lock.stat().st_size)
    assert reap.main(['--kill-stale']) == 0
    assert '\tstale-tty\t' in capsys.readouterr().out and lock.exists() and not sent
    assert reap.main(['--kill-stale', '--yes', '--hours', '1']) == 0
    assert sent == [(21, signal.SIGTERM), (22, signal.SIGTERM), (21, signal.SIGKILL), (22, signal.SIGKILL)]
    sent.clear()
    assert reap.main(['--kill-orphans']) == 0
    assert sent == [(20, signal.SIGTERM), (24, signal.SIGTERM), (20, signal.SIGKILL)] and not lock.exists()
    sent.clear()
    assert reap.main(['--pid', '10', '11', '12', '23', '27', '82']) == 1
    assert sent == [(23, signal.SIGTERM), (82, signal.SIGTERM), (23, signal.SIGKILL), (82, signal.SIGKILL)]

def test_subreaper_and_daemon(processes):
    reap, lock, process = processes
    process(100, name='systemd', args='/usr/lib/systemd/systemd\0--user\0')
    process(28, ppid=100)
    process(29, ppid=100, args='/bin/codex\0app-server-daemon\0')
    process(30, ppid=29, status='Z', name='helper')
    def orphans():
        return {p.pid for p in reap.scan_processes() if p.kind == 'orphan'}
    assert {28, 29, 30} & orphans() == {28}
    aged(lock.parent, 'registered.json', 0, '{"pid":82,"start_time":1}')
    assert {28, 29, 30} & orphans() == {28, 29}
    process(31, ppid=29, name='helper')
    assert 29 not in orphans()
    process(100, name='systemd', args='/usr/lib/systemd/systemd\0--system\0')
    assert orphans().isdisjoint({28, 29, 30, 31})

def test_drafts_sweep(tmp_path):
    close = load('close_cleanup', TOOLS / 'wos/close/cleanup.py')
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    drafts = tmp_path / 'outputs/.drafts'
    remove = [aged(drafts, 'empty', 2, ''), aged(drafts, 'old.tmp', 2, 'scratch')]
    old = aged(drafts, 'old.md', 15, 'restore me')
    keep = [aged(drafts, name, age, content) for name, age, content in [
        ('new.tmp', 1, ''), ('boundary.md', 14, 'exactly 14 days'),
        ('evidence.tmp', 20, 'evidence'), ('large.tmp', 20, 'x' * 5_000_001),
        ('tracked.tmp', 20, 'tracked'), ('linked.tmp', 20, 'referenced'),
        ('reviewed.tmp', 20, 'reviewed'), ('nested/old.tmp', 20, 'nested'),
        ('copy-a.md', 20, 'duplicate'), ('copy-b.md', 20, 'duplicate'),
    ]]
    note = aged(tmp_path, 'note.md', 20, 'See linked.tmp')
    (drafts / 'alias.tmp').symlink_to(note)
    aged(drafts.parent, 'delegate/recent.md', 2, 'See reviewed.tmp')
    subprocess.run(['git', 'add', str(note), str(drafts / 'tracked.tmp')], cwd=tmp_path, check=True)
    report = close.drafts_sweep(tmp_path, NOW)
    assert report[0] == 'drafts: deleted 2, quarantined 1' and len(report) == 5
    assert not any(p.exists() for p in [old, *remove])
    assert (drafts / 'alias.tmp').is_symlink() and all(p.exists() for p in [note, *keep])
    manifest, = (drafts / '.quarantine').rglob('manifest.json')
    record, = json.loads(manifest.read_text(encoding='utf-8'))
    saved = manifest.parent / record['stored']
    assert record['original'] == 'outputs/.drafts/old.md' and saved.read_text(encoding='utf-8') == 'restore me'
    close.drafts_sweep(tmp_path, NOW + 365 * DAY)
    assert saved.stat().st_mtime == NOW - 15 * DAY

def test_downloads_dry_run_keep_and_apply(cleanup, monkeypatch, capsys):
    home, ubuntu = cleanup[0], load('cleanup_ubuntu', TOOLS / 'disk/ubuntu')
    monkeypatch.setattr(ubuntu, 'time', SimpleNamespace(time=lambda: NOW))
    monkeypatch.setattr(ubuntu, 'WORKSPACE_DOWNLOADS', home / 'missing' / 'Downloads')
    folder = home / 'Downloads'
    keep = [aged(folder, n, 5, 'doc') for n in ('report.PDF', 'notes.md', 'letter.docx', 'house.skp', 'draft.tar.svg', 'unknown.custom')]
    recent = aged(folder, 'recent.deb', 0.5, 'recent')
    trash = [aged(folder, n, 5, 'xxx') for n in ('setup.AppImage', 'pack.tar.gz', 'fetch.part', 'video.mp4')]
    (folder / 'shortcut.zip').symlink_to(keep[0])
    assert ubuntu.main(['downloads', '--age-days', '1']) == 0
    shown = capsys.readouterr().out
    assert 'keep 7 files (24 bytes)' in shown and 'would delete 4 files (12 bytes)' in shown and all(p.exists() for p in trash)
    assert ubuntu.main(['downloads', '--apply']) == 0
    assert not any(p.exists() for p in trash) and recent.exists() and (folder / 'shortcut.zip').is_symlink()
    assert ubuntu.main(['downloads', '--apply', '--age-days', '0']) == 0 and not recent.exists() and all(p.exists() for p in keep)

@pytest.mark.parametrize('override', [False, True])
def test_downloads_preserves_takeout_and_documents(tmp_path, cleanup, monkeypatch, override):
    home, ubuntu = cleanup[0], load('cleanup_ubuntu', TOOLS / 'disk/ubuntu')
    workspace = tmp_path / 'workspace' / 'Downloads'
    monkeypatch.setattr(ubuntu, 'WORKSPACE_DOWNLOADS', workspace)
    monkeypatch.setattr(ubuntu, 'time', SimpleNamespace(time=lambda: NOW))
    folder = tmp_path / 'custom-downloads' if override else workspace
    keep = [aged(folder, n, 5, 'keep') for n in
            ('takeout-001.zip', '2026-TAKEOUT.tar.gz', 'My Google Photos.zip', 'draft.excalidraw',
             'analysis.ipynb', 'model.fbx', 'Google Photos/old.jpg', 'Takeout/photos.zip')]
    trash, untouched = aged(folder, 'installer.zip', 5, 'trash'), aged(home / 'Downloads', 'old.zip', 5, 'untouched')
    workspace_trash = aged(workspace, 'old.zip', 5, 'untouched') if override else None
    assert ubuntu.main(['downloads', '--apply', *(['--path', str(folder)] if override else [])]) == 0 and not trash.exists()
    assert all(p.exists() for p in [untouched, *keep, workspace_trash or untouched])

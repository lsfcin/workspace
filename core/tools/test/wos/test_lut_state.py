# Exercise workspace LUTs, boot snapshots and refresh hooks in isolated repositories.
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import WORKSPACE_ROOT

TOOL = WORKSPACE_ROOT / 'core/tools/wos/session'
sys.path.insert(0, str(TOOL))
import lut  # noqa: E402
from active_workers import process_start_time


def _git(repo, *args):
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True,
                          encoding='utf-8').stdout.strip()


def _write(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    return path


def _commit(repo, message):
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-m', message)


def _table(repo, kind):
    head, columns, *rows = (repo / '.wos' / f'{kind}.tsv').read_text(encoding='utf-8').splitlines()
    return head, columns.split('\t'), [row.split('\t') for row in rows]


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / 'workspace'
    path.mkdir()
    _git(path, 'init', '-b', 'work')
    for key, value in {'user.name': 'WOS Test', 'user.email': 'test@example.invalid',
                       'commit.gpgsign': 'false', 'core.hooksPath': '.git/hooks'}.items():
        _git(path, 'config', key, value)
    _write(path, '.gitignore', '.wos/\ncore/state/\n')
    return path


def test_lut_tables_and_deterministic_rebuild(repo):
    _write(repo, 'core/thing.py', '# Starts here\nclass Thing:\n    pass\n\n'
           'async def run():\n    """Primary\trole.\n    Second line."""\n    def nested(): pass\n')
    _write(repo, 'core/tests/test_thing.py', 'def test_thing(): pass\n')
    _write(repo, 'code/worker.py', 'def worker():\n    # Work here\n    pass\n')
    _write(repo, 'outside.py', 'def outside(): pass\n')
    _write(repo, 'core/test/helper.py', 'def helper(): pass\n')
    _write(repo, 'code/.venv/lib/dependency.py', 'def dependency(): pass\n')
    _write(repo, 'core/broken.py', 'def broken(\n')
    _write(repo, 'core/CONTEXT.md', '# Core\n')
    _write(repo, 'guide.md', '# Guide\n## ' + 'H' * 200 + '\n### Tip\n> A\tlong lead\n#### Detail\n'
           '```md\n# Code example\n```\n')
    _write(repo, 'outputs/local.md', '# Generated\n')
    _commit(repo, 'first tree')

    assert not lut.is_fresh(repo)
    counts = lut.refresh(repo)
    assert lut.is_fresh(repo)
    for kind, columns in {'sym': 'symbol file lines doc test', 'doc': 'file line level heading',
                          'map': 'glob role narrow_test sensitive'}.items():
        head, fields, rows = _table(repo, kind)
        assert head == '#tree=' + _git(repo, 'rev-parse', 'HEAD^{tree}')
        assert fields == columns.split()
        assert counts[kind] == len(rows)
        assert all(len(row) == len(fields) for row in rows)
    assert _table(repo, 'sym')[2] == [
        ['worker', 'code/worker.py', '1-3', 'Work here', '-'],
        ['Thing', 'core/thing.py', '2-3', 'Starts here', 'core/tests/test_thing.py'],
        ['run', 'core/thing.py', '5-8', 'Primary role.', 'core/tests/test_thing.py'],
    ]
    assert [row[1:] for row in _table(repo, 'doc')[2] if row[0] == 'guide.md'] == [
        ['1', '1', 'Guide'], ['2', '2', 'H' * 80], ['3', '3', 'Tip'], ['4', '0', 'A long lead'],
    ]
    assert not any(row[0].startswith('outputs/') for row in _table(repo, 'doc')[2])
    assert ['core/**', 'core', 'core/test', 'no'] in _table(repo, 'map')[2]

    files = list((repo / '.wos').glob('*.tsv'))
    before = {file: file.read_bytes() for file in files}
    assert lut.refresh(repo, force=True) == counts
    assert {file: file.read_bytes() for file in files} == before
    assert all(b'\r' not in data for data in before.values())
    assert _git(repo, 'status', '--porcelain') == ''


def test_freshness_follows_git_tree_and_force_reads_worktree(repo):
    _write(repo, 'app.py', 'def old(): pass\n')
    _commit(repo, 'seed')
    counts = lut.refresh(repo)
    sym = repo / '.wos/sym.tsv'
    before = sym.stat()
    _write(repo, 'app.py', 'def edited(): pass\n')
    assert not lut.is_fresh(repo) and lut.tree_sha(repo).endswith('+dirty')
    _git(repo, 'checkout', 'app.py')
    _git(repo, 'commit', '--allow-empty', '-m', 'same tree')
    assert lut.is_fresh(repo)
    assert lut.refresh(repo) == counts
    assert (sym.stat().st_ino, sym.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)

    _write(repo, 'app.py', 'def committed(): pass\n')
    _commit(repo, 'new tree')
    assert not lut.is_fresh(repo)
    assert lut.lookup(repo, 'COMMITTED', 'sym') == ['committed\tapp.py\t1-1\t-\t-']
    assert lut.is_fresh(repo)
    (repo / '.wos/doc.tsv').unlink()
    assert not lut.is_fresh(repo)
    assert lut.lookup(repo, 'committed', limit=1) and lut.is_fresh(repo)


def test_map_sensitivity_and_lookup_without_git(tmp_path):
    for subtree in ('branches/private', 'brain', 'academy/proposals', 'core/tools/mail', 'docs/segredos',
                    'core/tools/wos', 'core/tools/test/wos', 'branches-public'):
        _write(tmp_path, f'{subtree}/CONTEXT.md', '# Playbook\n')
    _write(tmp_path, 'core/tools/wos/tool.py', 'def Playbook(): pass\n')
    assert lut.tree_sha(tmp_path) == 'no-git' and lut.refresh(tmp_path) and not lut.is_fresh(tmp_path)
    _write(tmp_path, 'branches/private/secret.py', 'def Playbook_secret(): pass\n')
    assert lut.lookup(tmp_path, 'PLAYBOOK', 'sym')
    for kind in ('doc', 'sym'):
        assert not any(r.startswith(('branches/', 'brain/', 'docs/segredos/')) for r in lut.lookup(tmp_path, '', kind, 99))
    assert not lut.lookup(tmp_path, 'secret', 'sym')
    assert lut.lookup(tmp_path, 'PLAYBOOK', 'doc', limit=1)[0].endswith('\tPlaybook')
    assert lut.lookup(tmp_path, 'segredos', 'map')
    head, _, rows = _table(tmp_path, 'map')
    assert head == '#tree=no-git'
    sensitive = {row[0] for row in rows if row[-1] == 'yes'}
    assert {'branches/**', 'branches/private/**', 'brain/**', 'academy/proposals/**', 'core/tools/mail/**',
            '*segredos*', 'docs/segredos/**'} <= sensitive
    assert 'branches-public/**' not in sensitive
    assert ['core/tools/wos/**', 'core', 'core/tools/test/wos', 'no'] in rows
    assert lut.lookup(tmp_path, 'playbook', limit=0) == []


def test_lut_cli_checks_and_refreshes(repo):
    _write(repo, 'app.py', 'def sample(): pass\n')
    _commit(repo, 'first tree')
    cmd = [sys.executable, str(TOOL / 'lut.py'), '--repo', str(repo)]
    assert subprocess.run([*cmd, '--check']).returncode == 1
    result = subprocess.check_output([*cmd, '--lookup', 'SAMPLE', '--kind', 'sym', '--limit', '1'],
                                     encoding='utf-8')
    assert result == 'sample\tapp.py\t1-1\t-\t-\n'
    assert subprocess.run([*cmd, '--check']).returncode == 0
    assert not subprocess.check_output([*cmd, '--quiet', '--force'], encoding='utf-8')


def test_state_limits_and_read_only_snapshot(repo, monkeypatch):
    _write(repo, 'ISSUES.md', '# Issues\n## Open\n- Active issue\n- [x] Closed\n## Later\n- Ignore\n')
    _write(repo, 'ROADMAP.md', '# Roadmap\n## Agora\n- [one] ' + 'x' * 130 + '\n'
           '- [two] two\n- [three] three\n- [four] four\n## Later\n- [five] five\n')
    _commit(repo, 'workspace notes')
    _write(repo, 'core/state/fires.tsv', '# telemetry\ntag\tsession\none\ts1\none\ts2\n')
    try:
        start = process_start_time(os.getpid())
    except OSError:
        start = 0  # The registry keeps the reservation when process identity is unavailable.
    _write(repo, 'core/state/active_workers/live.json',
           json.dumps({'pid': os.getpid(), 'start_time': start, 'pool': 'codex'}))
    invalid = _write(repo, 'core/state/active_workers/invalid.json', '{}')
    monkeypatch.setenv('WOS_SESSION_STATE', str(repo / 'core/state'))
    from lock import lock_file
    _write(repo, lock_file(repo).relative_to(repo), f'owner-1\twork\t{repo}\n')
    cmd = [sys.executable, str(TOOL / 'state'), str(repo)]

    missing = subprocess.check_output(cmd, encoding='utf-8').splitlines()
    assert 3 <= len(missing) <= 25
    head = _git(repo, 'rev-parse', '--short', 'HEAD')
    assert f'repo: {repo.name} branch=work head={head} dirty=0 lock=owner-1' in missing
    assert 'lut: missing sym=- doc=- map=-' in missing
    assert 'pools: active=1 busy=codex' in missing and invalid.is_file()
    assert 'soaking/fires: 2 recorded' in missing and 'issues: open=1' in missing
    assert len(missing[-3]) == 100 and missing[-3].startswith('- [one]')
    assert missing[-2:] == ['- [two] two', '- [three] three']
    assert not (repo / '.wos').exists()

    _write(repo, '.gitignore', 'core/state/\n')
    refused = subprocess.run([*cmd, '--refresh'], capture_output=True, encoding='utf-8')
    assert refused.returncode == 1 and '.wos/ must be gitignored' in refused.stderr
    assert not (repo / '.wos').exists()
    _write(repo, '.gitignore', '.wos/\ncore/state/\n')
    refreshed = subprocess.check_output([*cmd, '--refresh'], encoding='utf-8')
    assert 'lut: fresh sym=0 doc=' in refreshed
    _write(repo, 'docs/new.md', '# New tree\n')
    _commit(repo, 'update notes')
    assert 'lut: stale' in subprocess.check_output(cmd, encoding='utf-8')
    assert _git(repo, 'status', '--porcelain') == ''


def test_checkout_and_merge_hooks_refresh_the_new_tree(repo):
    _write(repo, 'core/tools/wos/session/lut.py', '# Workspace marker\n')
    _commit(repo, 'seed')
    _git(repo, 'checkout', '-b', 'next')
    _write(repo, 'core/app.py', 'def added(): pass\n')
    _commit(repo, 'next tree')
    options = ('-c', f'core.hooksPath={WORKSPACE_ROOT / "core/hooks"}')
    _git(repo, *options, 'checkout', 'work')
    assert lut.is_fresh(repo) and lut.refresh(repo)['sym'] == 0
    _git(repo, *options, 'merge', '--ff-only', 'next')
    assert lut.is_fresh(repo) and lut.refresh(repo)['sym'] == 1
    assert _git(repo, 'status', '--porcelain') == ''


def test_post_commit_refreshes_before_auto_push_and_handles_errors(repo, monkeypatch):
    import post_commit

    processes = []
    popen = subprocess.Popen
    unavailable = False

    def record_process(command, **kwargs):
        refresh = command[0] == sys.executable
        if refresh and unavailable:
            raise OSError('fixture cannot start the interpreter')
        process = popen(command, **kwargs)
        if refresh:
            processes.append(process)
        return process

    _write(repo, 'core/tools/wos/session/lut.py', 'raise RuntimeError("use the installed tool")\n')
    _commit(repo, 'ship the LUT')
    monkeypatch.chdir(repo)
    monkeypatch.setattr(post_commit.feature_law, 'is_enabled', lambda _: False)
    monkeypatch.setattr(post_commit.subprocess, 'Popen', record_process)
    assert post_commit.main() == 0
    assert [process.wait(timeout=10) for process in processes] == [0]
    assert lut.is_fresh(repo)
    assert _git(repo, 'status', '--porcelain') == ''

    _write(repo, 'example.md', '# New heading\n')
    _commit(repo, 'change the tree')
    unavailable = True
    post_commit._refresh_luts(repo)
    assert not lut.is_fresh(repo)

def test_fires_isolation_and_report_arm(tmp_path, monkeypatch):
    import report, soaking
    monkeypatch.delenv('WOS_FIRES_PATH', raising=False); monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path / 'st'))
    monkeypatch.setattr(report, 'ROOT', tmp_path); monkeypatch.setattr(report, 'STATE', tmp_path / 'out')
    soaking.register('soaking-fires', 'audit', repo=tmp_path); report.arm('sess-1', 'claude')
    assert soaking.default_fires_path(tmp_path) == tmp_path / 'st/fires.tsv' and soaking.audit(tmp_path)['soaking-fires']['sessions'] == 1
    monkeypatch.delenv('WOS_SESSION_STATE', raising=False); soaking.record_fire('plan-diff', 'test-bogus', repo=tmp_path); assert not (tmp_path / 'core/state/fires.tsv').exists()

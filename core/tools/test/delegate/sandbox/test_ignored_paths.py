# T1 delegate sandbox: declared git-ignored paths reach the copy, and changes to ignored files are seen, judged and brought back.
import pathlib
import subprocess
import sys

import pytest

_TOOLS = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_TOOLS))
sys.path.insert(0, str(_TOOLS / 'delegate'))
import produce  # noqa: E402
import sandbox  # noqa: E402
import workers  # noqa: E402

REPLY = 'status: ok\n## Answer\ndone\n## Assumptions\nnone\n## Unverified\nnone\n## Left untouched\nnone\n'
NESTED = 'code/subrepo/lib.txt'


def _write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')


def _git(repo, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false',
                    '-c', 'core.hooksPath=/dev/null', *args], cwd=repo, check=True)


@pytest.fixture
def root(tmp_path, monkeypatch):
    import worker_guard
    monkeypatch.setattr(worker_guard, 'memory', lambda: None)
    monkeypatch.setattr(worker_guard, 'SLOTS', tmp_path / 'slots')
    monkeypatch.setattr(worker_guard, 'ACTIVE', tmp_path / 'active_workers')
    monkeypatch.setattr(produce, 'RUNS', tmp_path / 'delegations.tsv')
    repo = tmp_path / 'repo'
    _write(repo / '.gitignore', 'outputs/\ncode/subrepo\n')
    _git(repo, 'init', '-q')
    _git(repo, 'add', '.gitignore')
    _git(repo, 'commit', '-qm', 'base')
    _write(repo / 'outputs/in.txt', 'input\n')
    _write(repo / 'outputs/old.txt', 'old\n')
    _write(repo / NESTED, 'nested\n')
    _git(repo / 'code/subrepo', 'init', '-q')
    return repo


@pytest.fixture
def copy(root):
    made = sandbox.make(root, extra=['outputs/', NESTED])
    yield made
    sandbox.drop(made)


def _contract(read, write, check):
    return (f'---\ngoal: use ignored paths\nwork: test\nrole: \'-\'\nread_paths: [{read}]\nwrite_paths: [{write}]\n'
            f'checks: ["{check}"]\nattempt: 1/1\nreturn: artifact\n---\n')


def _run(root, contract, act):
    def caller(worker, prompt, role, *, cwd, write, judge):
        act(pathlib.Path(cwd))
        return workers.Result(worker, 'm', 'ok', REPLY, 0.1)

    return produce.produced(contract, works={'test'}, roles={'-': ''}, rows=[{'worker': 'a'}], caller=caller, root=root)


def test_contract_reads_and_writes_in_an_ignored_directory(root):
    def act(cwd):
        assert (cwd / 'outputs/in.txt').read_text(encoding='utf-8') == 'input\n'
        _write(cwd / 'outputs/new/report.md', 'report\n')

    status, report = _run(root, _contract('outputs/in.txt', 'outputs/new/report.md', 'test -f outputs/new/report.md'), act)
    assert status == 'ok', report
    assert (root / 'outputs/new/report.md').read_text(encoding='utf-8') == 'report\n'
    assert '\nwrote outputs/new/report.md ' in report


def test_declared_nested_repo_files_exist_and_are_not_reported_unchanged(copy):
    assert (copy / NESTED).read_text(encoding='utf-8') == 'nested\n'
    assert not (copy / 'code/subrepo/.git').exists()
    assert sandbox.changed(copy) == []
    assert sandbox.diff(copy) == ''


def test_modified_deleted_and_created_ignored_files_show_in_changed_and_diff(copy):
    _write(copy / NESTED, 'edited\n')
    (copy / 'outputs/old.txt').unlink()
    _write(copy / 'outputs/made.txt', 'made\n')
    _write(copy / 'outputs/__pycache__/x.pyc', 'cache\n')
    _write(copy / 'outputs/.coverage', 'cache\n')
    assert sandbox.changed(copy) == [NESTED, 'outputs/made.txt', 'outputs/old.txt']
    diff = sandbox.diff(copy)
    assert '-nested\n+edited\n' in diff
    assert '--- a/outputs/old.txt\n+++ /dev/null\n' in diff
    assert '--- /dev/null\n+++ b/outputs/made.txt\n+made\n' in diff


def test_an_ignored_write_outside_write_paths_is_rejected(root):
    def act(cwd):
        _write(cwd / 'outputs/ok.txt', 'ok\n')
        _write(cwd / NESTED, 'tampered\n')

    status, report = _run(root, _contract(NESTED, 'outputs/ok.txt', 'true'), act)
    assert status == 'fail'
    assert f'you changed {NESTED}, outside write_paths' in report
    assert (root / NESTED).read_text(encoding='utf-8') == 'nested\n'
    assert not (root / 'outputs/ok.txt').exists()


def test_a_failed_check_keeps_the_copy_with_the_ignored_write(root):
    status, report = _run(root, _contract('outputs/in.txt', 'outputs/out.txt', 'false'),
                          lambda cwd: _write(cwd / 'outputs/out.txt', 'near miss\n'))
    assert status == 'fail'
    kept = pathlib.Path(report.split('kept: ', 1)[1].split(' (', 1)[0])
    try:
        assert (kept / 'outputs/out.txt').read_text(encoding='utf-8') == 'near miss\n'
    finally:
        sandbox.drop(kept)


def test_files_a_check_generates_in_ignored_paths_are_not_left_as_changes(copy):
    _write(copy / 'outputs/worker.txt', 'worker\n')
    assert sandbox.check(copy, ['echo x > outputs/check.log'])[0][1] == 0
    assert sandbox.changed(copy) == ['outputs/worker.txt']


def test_snapshot_of_the_real_repo_does_not_scan_ignored_paths(root):
    assert not (root / '.git' / sandbox.MARKER).exists()
    assert set(sandbox.snapshot(root)) == {''}


@pytest.mark.parametrize('cap', ['EXTRA_FILES', 'EXTRA_BYTES'])
def test_extra_over_the_cap_raises_and_leaves_no_copy(root, monkeypatch, cap):
    monkeypatch.setattr(sandbox, cap, 1)
    before = set(sandbox._ACTIVE)
    with pytest.raises(ValueError, match='declared ignored paths exceed'):
        sandbox.make(root, extra=['outputs/'])
    assert sandbox._ACTIVE == before

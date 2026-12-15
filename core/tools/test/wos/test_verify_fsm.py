# Exercise the verify wizard with isolated contracts and symbol tables.
import subprocess
import sys

import pytest

import fsm
from conftest import WORKSPACE_ROOT

WIZARD = WORKSPACE_ROOT / 'core/tools/verify/fsm.py'
SYMBOL_HEADER = '#tree=no-git\nsymbol\tfile\tlines\tdoc\ttest\n'


def _cli(repo, *args):
    return subprocess.run([sys.executable, str(WIZARD), *args], cwd=repo,
                          capture_output=True, encoding='utf-8')


def _table(repo, *rows):
    table = repo / '.wos/sym.tsv'
    table.parent.mkdir()
    table.write_text(SYMBOL_HEADER + '\n'.join(rows) + '\n', encoding='utf-8', newline='\n')
    return table


@pytest.mark.parametrize('level', ['fast', 'full'])
def test_green_advances_using_declared_contract(tmp_path, level):
    repo = tmp_path / 'repository'
    repo.mkdir()
    (repo / 'verify.py').write_text(
        f'import sys\nassert sys.argv[1:] == [{level!r}]\n', encoding='utf-8', newline='\n')
    (repo / 'Makefile').write_text('verify-fast:\nverify-full:\n', encoding='utf-8', newline='\n')

    result = _cli(tmp_path, '--repo', str(repo), level) if level == 'full' else _cli(repo)

    assert result.returncode == 0
    assert result.stdout == f'ADVANCE verify.py {level}\n'
    assert result.stderr == ''


def test_full_uses_shared_fast_fallback(tmp_path, monkeypatch):
    (tmp_path / 'package.json').write_text('{"scripts": {"verify:fast": "example"}}',
                                           encoding='utf-8', newline='\n')

    def run(root, declared, timeout):
        assert root == tmp_path
        assert declared == ['npm run verify:fast', 'npm', 'run', '--silent', 'verify:fast']
        assert timeout == 9
        return 0, ''

    monkeypatch.setattr(fsm.contract, 'run', run)
    assert fsm.verify(tmp_path, 'full', timeout=9) == (0, 'ADVANCE npm run verify:fast')


def test_missing_declaration_asks_lucas(tmp_path):
    result = _cli(tmp_path, '--repo', str(tmp_path), 'full')

    assert result.returncode == 20
    assert 'ASK_LUCAS' in result.stdout
    assert 'verify:full' in result.stdout


def test_missing_runner_asks_lucas(tmp_path, monkeypatch):
    (tmp_path / 'Makefile').write_text('verify-fast:\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(fsm.contract, 'which', lambda program: None)

    code, message = fsm.verify(tmp_path)

    assert code == 20
    assert message.startswith('ASK_LUCAS')
    assert 'make: not installed' in message


@pytest.mark.parametrize('args', [('typo',), ('--timeout', '0'), ('--repo', 'missing')])
def test_invalid_cli_aborts(tmp_path, args):
    result = _cli(tmp_path, *args)

    assert result.returncode == 30
    assert 'FAIL_DIGEST' not in result.stdout
    assert 'Traceback' not in result.stderr


def test_runner_launch_error_aborts(tmp_path, monkeypatch):
    (tmp_path / 'verify.py').touch()

    def denied(*args):
        raise PermissionError('cannot start runner')

    monkeypatch.setattr(fsm.contract, 'run', denied)

    code, message = fsm.verify(tmp_path)

    assert code == 30
    assert 'cannot start runner' in message


def test_interrupted_runner_aborts(tmp_path, monkeypatch):
    (tmp_path / 'verify.py').touch()
    monkeypatch.setattr(fsm.contract, 'run', lambda *args: (-9, 'interrupted'))

    code, message = fsm.verify(tmp_path)

    assert code == 30
    assert message.splitlines() == ['FAIL_DIGEST verify.py fast (exit -9)', 'interrupted']


def test_red_digest_keeps_matching_frame_and_symbol_within_limit(tmp_path):
    wrong_path = 'compute\tother/worker.py\t8-14\tWrong file.\t-'
    wrong_range = 'compute\tapp/worker.py\t20-30\tWrong line.\t-'
    match = 'compute\tapp/worker.py\t8-14\tCalculate.\ttests/test_worker.py'
    table = _table(tmp_path, wrong_path, wrong_range, match)
    original = table.read_bytes()
    (tmp_path / 'verify.py').write_text(
        'import sys\n'
        'print(\'  File "app/worker.py", line 11, in compute\')\n'
        'print(\'  File "/external/worker.py", line 11, in compute\')\n'
        'for number in range(40):\n'
        '    print(f"log {number}")\n'
        'sys.stdout.flush()\n'
        'print("\\x1b[31mAssertionError: wrong total\\x1b[0m", file=sys.stderr, flush=True)\n'
        'sys.exit(7)\n', encoding='utf-8', newline='\n')

    result = _cli(tmp_path, 'fast')

    assert result.returncode == 10
    lines = result.stdout.splitlines()
    assert len(lines) == 15
    assert lines[0] == 'FAIL_DIGEST verify.py fast (exit 7)'
    assert '  File "app/worker.py", line 11, in compute' in lines
    assert 'AssertionError: wrong total' in lines
    assert 'log 39' in lines
    assert lines[-1] == 'sym.tsv: ' + match
    assert table.read_bytes() == original
    assert {path.name for path in table.parent.iterdir()} == {'sym.tsv'}
    assert result.stdout == _cli(tmp_path, 'fast').stdout


def test_nested_repo_uses_workspace_symbol_path(tmp_path, monkeypatch):
    repo = tmp_path / 'code/project'
    repo.mkdir(parents=True)
    (repo / 'verify.py').touch()
    row = 'work\tcode/project/src/work.py\t1-3\t-\t-'
    _table(tmp_path, 'bad\tcode/project/src/work.py\tmalformed\t-\t-', row)
    monkeypatch.setattr(fsm.contract, 'run', lambda *args: (1, 'src/work.py:3:1: error'))

    code, message = fsm.verify(repo)

    assert code == 10
    assert message.splitlines()[-1] == 'sym.tsv: ' + row


def test_digest_uses_last_indexed_frame(tmp_path, monkeypatch):
    (tmp_path / 'verify.py').touch()
    caller = 'caller\tworker.py\t1-4\t-\t-'
    callee = 'callee\tworker.py\t7-9\t-\t-'
    _table(tmp_path, caller, callee)
    absolute = tmp_path / 'worker.py'
    log = (f'  File "{absolute}", line 3, in caller\n'
           f'  File "{absolute}", line 8, in callee\nValueError: bad input')
    monkeypatch.setattr(fsm.contract, 'run', lambda *args: (1, log))

    code, message = fsm.verify(tmp_path)

    assert code == 10
    assert message.splitlines()[-1] == 'sym.tsv: ' + callee


@pytest.mark.parametrize('log', ['', 'app/worker.py:9: failure'])
def test_red_without_table_still_returns_digest(tmp_path, monkeypatch, log):
    (tmp_path / 'verify.py').touch()
    monkeypatch.setattr(fsm.contract, 'run', lambda *args: (1, log))

    code, message = fsm.verify(tmp_path)

    assert code == 10
    assert message.splitlines() == ['FAIL_DIGEST verify.py fast (exit 1)', log or '(no output)']
    assert not (tmp_path / '.wos').exists()

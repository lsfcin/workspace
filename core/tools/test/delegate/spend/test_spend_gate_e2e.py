# Run the ask entrypoint with real approval and artifact checks, using a local Claude stub.
import json
import re
import runpy
import subprocess
import sys
from functools import partial
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest

import delegation, plan, plan_ops, produce, read_route, score, spend_gate, workers
from conftest import WORKSPACE_ROOT
from produce_helpers import REPLY, root  # noqa: F401

ASK = WORKSPACE_ROOT / 'core/tools/delegate/ask'
EXTREME, NORMAL = 'claude-high', 'claude-medium'
FAILURE = 'check failed (exit 1): false'


@pytest.fixture
def cli(root, tmp_path, monkeypatch, capsys):
    state = tmp_path / 'core/state'
    calls = tmp_path / 'calls.jsonl'
    stub = tmp_path / 'claude'
    stub.write_text('#!/usr/bin/env python3\n' + dedent(f'''\
        import json, os, sys
        from pathlib import Path
        with Path({str(calls)!r}).open('a', encoding='utf-8', newline='\\n') as stream:
            stream.write(json.dumps(sys.argv[-1]) + '\\n')
        if os.environ.get('STUB_TIMEOUT'):
            sys.exit(124)
        if 'acceptEdits' in sys.argv:
            Path('artifact.txt').write_text('draft\\n', encoding='utf-8', newline='\\n')
        print(json.dumps(dict(type='result', is_error=False, result={REPLY!r},
                              usage=dict(input_tokens=1, output_tokens=1))))
        '''), encoding='utf-8', newline='\n')
    stub.chmod(0o755)
    rows = {r['worker']: {**r, 'chain': '1' if r['worker'] == EXTREME else '-'}
            for r in workers.catalog() if r['worker'] in (EXTREME, NORMAL)}
    (root / 'core').mkdir()
    (root / 'core/roles').symlink_to(WORKSPACE_ROOT / 'core/roles', target_is_directory=True)
    monkeypatch.setattr(workers, 'ROOT', root)
    monkeypatch.setattr(workers, 'LOG', state / 'workers.tsv')
    monkeypatch.setattr(workers, 'catalog', lambda: list(rows.values()))
    monkeypatch.setattr(workers, 'busy_pools', set)
    monkeypatch.setenv('CLAUDE', str(stub))
    monkeypatch.delenv('STUB_TIMEOUT', raising=False)
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(state))
    monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path / 'session'))
    monkeypatch.setenv('WOS_SESSION_ID', 'spend-test')
    monkeypatch.setattr(plan, 'run_plan', partial(plan.run_plan, root=root))
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    monkeypatch.setattr(sys, 'argv', [])
    monkeypatch.setattr(spend_gate, 'live', lambda: True)
    clock = [1_700_000_000.0]
    monkeypatch.setattr(spend_gate.time, 'time', lambda: clock[0])
    turn = ['claude', 'spend-test', 'first', clock[0], '']
    monkeypatch.setattr(spend_gate.turn_approval, '_inspect', lambda: tuple(turn))

    def spawn(cmd, *, cwd, timeout, **metadata):
        assert cmd[:6] == ['env', '-u', 'CLAUDE_CODE_SESSION_ID', '-u', 'CLAUDECODE', str(stub)]
        result = subprocess.run(cmd, cwd=cwd, timeout=timeout, capture_output=True,
                                text=True, encoding='utf-8', check=False)
        return result.returncode, result.stdout, result.stderr

    def invoke(*args):
        sys.argv = [str(ASK), *map(str, args)]
        with pytest.raises(SystemExit) as exc:
            runpy.run_path(str(ASK), run_name='__main__')
        return exc.value.code, capsys.readouterr()

    def mint(args):
        result, output = invoke(*args)
        assert result == 77
        return re.search(r'CODE ([0-9a-f]{12}) expires', output.err)[1]

    monkeypatch.setattr(workers.worker_guard, 'spawn', spawn)
    log = state / 'delegations.tsv'
    monkeypatch.setattr(produce, 'RUNS', log)
    monkeypatch.setattr(produce, 'produced', partial(produce.produced, root=root))
    yield SimpleNamespace(invoke=invoke, mint=mint, state=state, root=root,
                          calls=calls, log=log, rows=rows, turn=turn, clock=clock)
    spend_gate.reset()


def _write_contract(cli, attempt=None):
    fields = {'goal': 'Write a draft', 'work': 'draft', 'role': 'gatherer', 'return': 'answer'}
    if attempt:
        fields.update({'return': 'artifact', 'attempt': attempt, 'write_paths': ['artifact.txt'], 'checks': ['false']})
    path = cli.root / 'contract.md'
    path.write_text(delegation.render_contract(fields, '## Context\nKeep this context.'),
                    encoding='utf-8', newline='\n')
    return path


def _plan(cli, contract):
    row = cli.rows[EXTREME]
    step = dict(id='T1', kind='worker', role='gatherer', depends_on=[], read_paths=[], write_paths=[],
                contract=contract.name, route=EXTREME, model=row['id'], pool=row['pool'], expect_s=60, expect_tok=1000)
    plan_ops.save_plan(cli.state, dict(plan_id='sample', created_at='2026-12-23T12:00:00Z', steps=[step]))
    return ['run', 'sample', 'T1']


def _approve(cli, args, code):
    cli.clock[0] += 5.0
    cli.turn[2:4] = [cli.turn[2] + '-next', cli.clock[0]]
    return cli.invoke(*args, '--approve', code)


@pytest.mark.parametrize('route', ['contract', 'only', 'run', 'raw', 'debate', 'read'])
def test_gate_at_every_cli_route(cli, monkeypatch, route):
    contract = _write_contract(cli)
    plain = cli.root / 'proposal.md'
    plain.write_text('A proposal to discuss.\n', encoding='utf-8', newline='\n')
    if route == 'read':
        monkeypatch.setattr(read_route, 'select_route', lambda *a, **kw: (cli.rows[EXTREME], '', [], {}))
    routes = {
        'contract': [contract], 'only': ['--only', EXTREME, contract],
        'raw': ['--raw', plain], 'debate': ['--debate', plain],
        'read': ['read', 'Read these notes'],
    }
    args = _plan(cli, contract) if route == 'run' else routes[route]
    code = cli.mint(args)
    for path in (cli.calls, cli.log, cli.state / 'plan_runs.tsv', workers.LOG,
                 workers.LOG.with_name('worker-context.tsv')):
        assert not path.exists()

    status, output = _approve(cli, args, code)
    assert status == 0, output.err
    assert len(cli.calls.read_text(encoding='utf-8').splitlines()) == 1
    assert 'done' in output.out
    if route == 'run':
        assert len(plan_ops.runs(cli.state, 'sample')) == 1
    if route == 'debate':
        assert '## advocate (claude-high opus)' in output.out


@pytest.mark.parametrize('attempt', ['1/2', '1/1'])
def test_failed_artifact_preserves_copy_and_rates_real_failure(cli, attempt):
    args = ['--only', EXTREME, _write_contract(cli, attempt)]
    code = cli.mint(args)
    assert not cli.log.exists() and not cli.calls.exists()
    ticket = cli.state / f'spend_{code}.json'
    digest = json.loads(ticket.read_text(encoding='utf-8'))['digest']
    status, output = _approve(cli, args, code)
    assert status == 1 and FAILURE in output.out
    assert not ticket.exists()
    assert len(cli.calls.read_text(encoding='utf-8').splitlines()) == 1
    kept = re.search(r'^kept: (.+) \(the last failed copy;', output.out, re.M)[1]
    assert (Path(kept) / 'artifact.txt').read_text(encoding='utf-8') == 'draft\n'
    assert not (cli.root / 'artifact.txt').exists()
    fields = cli.log.read_text(encoding='utf-8').strip().split('\t')
    assert fields[-2:] == ['-1', FAILURE]
    assert score.penalties(cli.log) == {EXTREME: 1}

    retries = list(cli.state.glob('spend_retry_*.md'))
    if attempt == '1/1':
        assert not retries and 'Re-plan' in output.out
        return
    retry, = retries
    assert fields[3].endswith(f' → {EXTREME}: spent')
    contract = delegation.parse(retry.read_text(encoding='utf-8'))
    assert contract['attempt'] == (2, 2) and FAILURE in contract['sections']['Last Failure']
    args = ['--only', EXTREME, retry]
    retry_code = cli.mint(args)
    retry_ticket = cli.state / f'spend_{retry_code}.json'
    assert json.loads(retry_ticket.read_text(encoding='utf-8'))['digest'] != digest
    status, output = _approve(cli, args, retry_code)
    assert status == 1 and f'{EXTREME} try 2: {FAILURE}' in output.out
    first, second = map(json.loads, cli.calls.read_text(encoding='utf-8').splitlines())
    assert 'attempt 1 of 2' in first and 'attempt 2 of 2' in second
    assert FAILURE in delegation.sections(second)['Last Failure']
    assert list(cli.state.glob('spend_retry_*.md')) == [retry]


def test_approval_covers_watched_write_paths(cli):
    args = ['--only', EXTREME, _write_contract(cli, '1/2')]
    code = cli.mint(args)
    (cli.root / 'artifact.txt').write_text('Changed after minting.\n', encoding='utf-8', newline='\n')
    status, output = _approve(cli, args, code)
    assert status == 77 and 'does not match the payload or watched paths' in output.err
    assert not cli.calls.exists() and not cli.log.exists()


def test_timeout_consumes_code_and_explains_rerun(cli, monkeypatch):
    args = ['--only', EXTREME, _write_contract(cli, '1/2')]
    code = cli.mint(args)
    monkeypatch.setenv('STUB_TIMEOUT', '1')
    status, output = _approve(cli, args, code)
    assert status == 1
    assert 'CODE was spent (timeout). A rerun requires a new CODE.' in output.out
    assert not list(cli.state.glob('spend_*'))
    status, output = _approve(cli, args, code)
    assert status == 77 and 'in use, or spent' in output.err
    assert len(cli.calls.read_text(encoding='utf-8').splitlines()) == 1


def test_retry_oserror_keeps_report_and_warns_once(cli, monkeypatch, capsys):
    def fail_retry(_contract, report):
        emitted = capsys.readouterr()
        assert emitted.out == report and not emitted.err
        assert report.startswith('status: fail\nroute: ')
        assert '\nkept: ' in report and f'## Last Failure\n{FAILURE}' in report
        raise OSError('disk error\nextra line')

    args = ['--only', EXTREME, _write_contract(cli, '1/2')]
    code = cli.mint(args)
    monkeypatch.setattr(spend_gate, 'retry', fail_retry)
    status, output = _approve(cli, args, code)
    assert status == 1 and not output.out
    assert output.err.splitlines() == ['spend: could not write the retry contract']


def test_normal_worker_needs_no_code(cli):
    status, output = cli.invoke('--only', NORMAL, _write_contract(cli))
    assert status == 0 and 'done' in output.out
    assert len(cli.calls.read_text(encoding='utf-8').splitlines()) == 1
    assert not list(cli.state.glob('spend_*'))


def test_session_prune_includes_spend_stores():
    hook = WORKSPACE_ROOT / 'core/hooks/session/session-prune.py'
    assert 'spend_*' in runpy.run_path(str(hook))['STORES']

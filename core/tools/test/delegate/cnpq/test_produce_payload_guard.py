# Unit tests for ConfidentialPayload handling in delegate/produce.py.
from functools import partial
import pathlib

import pytest

import delegation
import produce
import sandbox
import workers
from produce_helpers import CONTRACT, REPLY, _stub_guard, root  # noqa: F401


@pytest.mark.parametrize('case', ['first', 'retry', 'sensitive', 'next-route', 'critic'])
def test_produced_retains_edits_and_filters_the_failure_on_payload_block(root, monkeypatch, case):
    sensitive = f"{'Pro' + 'posta'} {'sigi' + 'losa'} do {'CN' + 'Pq'}: synthetic project title"
    with pytest.raises(delegation.ConfidentialPayload) as refusal:
        delegation.require_payload(sensitive, local=False)
    head = sensitive if case == 'sensitive' else 'diagnostic head'
    diagnostic = head.ljust(1184, 'x') + '\ndiagnostic tail'
    contract = CONTRACT.replace('test -f artifact.txt', 'grep -qx ready artifact.txt || (cat artifact.txt; exit 1)')
    routes = ['a', 'b'] if case == 'next-route' else ['a']
    if case == 'next-route':
        contract = contract.replace('1/2', '1/1')
    if case == 'critic':
        contract = contract.replace('return: artifact', 'critic: always\nreturn: artifact')
        monkeypatch.setattr(produce, 'critic_rows', lambda *_: [{'worker': 'reviewer'}])
    calls = []

    def caller(worker, prompt, role, *, cwd, write, **kwargs):
        copy = pathlib.Path(cwd)
        calls.append((worker, copy))
        delegation.require_payload(prompt, local=False)
        if case == 'first' or worker != 'a' or (len(calls) == 2 and case != 'critic'):
            raise refusal.value
        content = diagnostic if len(calls) == 1 else 'ready\n'
        (copy / 'artifact.txt').write_text(content, encoding='utf-8', newline='\n')
        return workers.Result(worker, 'm', 'ok', REPLY, 0.1)

    rows = [{'worker': worker} for worker in routes]
    run = partial(produce.produced, contract, {'test'}, {'-': ''}, rows, caller=caller, root=root)
    if case == 'first':
        with pytest.raises(delegation.ConfidentialPayload) as raised:
            run()
        assert raised.value is refusal.value and not produce.RUNS.exists()
        assert len(calls) == 1 and not calls[0][1].exists()
        return
    status, report = run()
    workers_called = {'next-route': ['a', 'b'], 'critic': ['a', 'a', 'reviewer']}.get(case, ['a', 'a'])
    assert status == 'fail' and [worker for worker, _ in calls] == workers_called
    kept = calls[0][1]
    assert f'\nkept: {kept} (' in report and not (root / 'artifact.txt').exists()
    assert (kept / 'artifact.txt').read_text(encoding='utf-8') == ('ready\n' if case == 'critic' else diagnostic)
    if case == 'next-route':
        assert calls[1][1] != kept and not calls[1][1].exists()
    trail = {'next-route': 'b try 1', 'critic': 'critic'}.get(case, 'a try 2') + ': payload blocked'
    row, = produce.RUNS.read_text(encoding='utf-8').splitlines()
    assert trail in report and trail in row and row.split('\t')[2] == 'fail'
    last = delegation.sections(report)['Last Failure']
    message = str(refusal.value)
    assert last == (message if case == 'sensitive' else f'{diagnostic[-(1199 - len(message)):]}\n{message}')
    assert sensitive not in report and sensitive not in row
    sandbox.drop(kept)

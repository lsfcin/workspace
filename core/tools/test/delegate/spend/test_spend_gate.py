# Exercise spend approval with local state and a stub worker.
import multiprocessing, re, sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import delegation, plan_route, spend_gate as gate, workers

ROW = next(row for row in workers.catalog() if row['worker'] == 'claude-high')

@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    state = tmp_path / 'state'
    turn = ['claude', 'session', 'first', 999., '']
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(state))
    monkeypatch.setattr(gate.turn_approval, '_inspect', lambda: tuple(turn))
    monkeypatch.setattr(gate.time, 'time', lambda: 1000.)
    monkeypatch.setattr(workers, 'find', lambda harness: '/stub')
    monkeypatch.setattr(sys, 'argv', ['ask', '--only', ROW['worker'], 'prompt.md'])
    gate.reset()
    yield state, turn
    gate.reset()

def result(status='ok'):
    return workers.Result(ROW['worker'], ROW['id'], status, '', 0.)

def charge(call=lambda *args, **kwargs: result(), payload='draft this'):
    return gate.charge(ROW, call, ROW['worker'], payload)

def refused(reason, **kwargs):
    with pytest.raises(gate.SpendStop, match=reason):
        charge(**kwargs)

def mint():
    with pytest.raises(gate.SpendStop, match=r'CODE [0-9a-f]+ expires') as exc:
        charge()
    return re.search(r'CODE ([0-9a-f]+)', str(exc.value))[1]

def approve(turn, code):
    turn[2:4] = ['later', 1001.]
    gate.reset(code)

@pytest.mark.parametrize('argv', [['run', 'plan-id'], ['--only', ROW['worker'], 'prompt.md']])
def test_guarded_mints_and_removes_approval_option(isolated, capsys, argv):
    _, turn = isolated
    sys.argv[:] = ['ask', *argv]
    gate.reset('stale')
    assert gate.guarded(charge) == gate.EXIT == 77
    message = capsys.readouterr().err
    code = re.search(r'CODE ([0-9a-f]+) expires in 900 seconds', message)[1]
    assert 'pass the prompt by file and use --out FILE' in message
    turn[2:4] = ['later', 1001.]
    sys.argv.extend(['--approve', code])
    assert gate.guarded(lambda: 0 if charge().status == 'ok' else 1) == 0
    assert sys.argv == ['ask', *argv]

def test_unanswered_and_mismatched_turns_leave_ticket(isolated):
    state, turn = isolated
    turn[4] = 'missing transcript'
    refused('missing transcript')
    assert not state.exists()
    turn[4] = ''
    code = mint()
    gate.reset(code)
    for turn_id, diagnostic, match in [('first', '', 'later human turn'),
                                       ('queued', '', 'submitted after'),
                                       ('later', 'proof unreadable', 'proof unreadable')]:
        turn[2], turn[4] = turn_id, diagnostic
        refused(match)
    turn[4] = ''
    approve(turn, code)
    refused('does not match', payload='changed draft')
    assert charge().status == 'ok'

@pytest.mark.parametrize('status', ['ok', 'fail', 'timeout', 'quota', 'exception'])
def test_call_consumes_code(isolated, status):
    _, turn = isolated
    code = mint()
    approve(turn, code)
    crashing = status == 'exception'
    call = Mock(return_value=result(status), side_effect=RuntimeError('stub exception') if crashing else None)
    failure = pytest.raises(RuntimeError, match='stub exception') if crashing else nullcontext()
    with failure:
        assert charge(call).status == status
    assert charge(call).status == 'spent'
    gate.reset(code)
    refused('spent', call=call)
    call.assert_called_once_with(ROW['worker'], 'draft this', '-')

@pytest.mark.parametrize('now', [1899., 1900.])
def test_busy_preserves_ticket_and_original_expiry(isolated, monkeypatch, now):
    state, turn = isolated
    code = mint()
    approve(turn, code)
    path = state / f'spend_{code}.json'
    original = path.read_bytes()
    monkeypatch.setattr(gate.time, 'time', lambda: 1899.)
    assert charge(lambda *args: result('busy')).status == 'busy'
    assert path.read_bytes() == original
    gate.reset(code)
    monkeypatch.setattr(gate.time, 'time', lambda: now)
    if now == 1900.:
        refused('expired')
    else:
        assert charge().status == 'ok'

@pytest.mark.parametrize('status', ['missing', 'secret-blocked'])
@pytest.mark.parametrize('has_code', [False, True])
def test_preflight_does_not_mint_or_claim(isolated, monkeypatch, status, has_code):
    state, turn = isolated
    if has_code:
        approve(turn, mint())
    if status == 'missing':
        monkeypatch.setattr(workers, 'find', lambda harness: None)
    payload = 'draft this' if status == 'missing' else 'CPF\n' + '0' * 11
    before = {p.name: p.read_bytes() for p in state.glob('*')}
    assert len(before) == int(has_code)
    assert charge(payload=payload).status == status
    assert {p.name: p.read_bytes() for p in state.glob('*')} == before

def test_watched_absence_content_and_ignored_entries(tmp_path, isolated):
    _, turn = isolated
    folder = tmp_path / 'tree'
    folder.mkdir()
    assert list(gate._snapshot(tmp_path, ['new.py'])) == [('new.py', 'absent')]
    for name in ['z.py', 'a.py']:
        (folder / name).touch()
    before = list(gate._snapshot(tmp_path, ['tree']))
    assert [entry[0] for entry in before] == ['tree', 'tree/a.py', 'tree/z.py']
    gate.watch(tmp_path, ['tree', Path('new.py')])
    approve(turn, mint())
    gate.watch(tmp_path, ['new.py', 'tree'])
    for name in ['.git', '__pycache__']:
        (folder / name).mkdir()
        (folder / name / 'extra').touch()
    for changed in [tmp_path / 'new.py', folder / 'nested.py']:
        changed.write_text('changed', encoding='utf-8', newline='\n')
        refused('does not match')
        changed.unlink()
    assert charge().status == 'ok'

def test_hash_refuses_symlink_size_and_oserror(tmp_path, monkeypatch):
    (tmp_path / 'tree').mkdir()
    link = tmp_path / 'tree' / 'link'
    link.symlink_to(tmp_path, target_is_directory=True)
    gate.watch(tmp_path, ['tree'])
    refused('directory symlink')
    link.unlink()
    with link.open('wb') as stream:
        stream.truncate(gate.MAX_BYTES + 1)
    refused('64 MB')
    monkeypatch.setattr(Path, 'lstat', Mock(side_effect=PermissionError('denied')))
    refused('cannot hash.*denied')

def test_directory_listing_stops_at_entry_cap(tmp_path, monkeypatch):
    entries = (SimpleNamespace(name=str(i)) for i in range(2005))
    monkeypatch.setattr(gate.os, 'scandir', lambda path: nullcontext(entries))
    gate.watch(tmp_path, ['.'])
    refused('2,000 entries')
    assert next(entries).name == '2001'

def test_deadline_normalizes_only_generated_header():
    def digest(payload):
        return gate._digest(ROW['worker'], ROW['id'], payload, '-')
    body = '## Context\nwork: draft  (attempt 1 of 2)\ndeadline: 10s\nbudget: ~75000 tokens'
    c = delegation.parse(delegation.render_contract({'goal': 'draft', 'work': 'draft'}, body))
    first = 'Role instructions\n\n' + delegation.prompt(c, '', [], timeout=5)
    assert digest(first) != digest(first.replace('deadline: 10s', 'deadline: 20s'))
    assert digest(first) == digest(first.replace('deadline: 5s', 'deadline: 6s'))

@pytest.mark.parametrize('status,attempt,evidence,write_error,offers', [
    ('ok', '1/2', 'failed check\n## Answer\nmore evidence', False, True),
    ('ok', '1/1', 'failed check', False, False), ('ok', '1/2', 'failed check', True, False),
    ('fail', '1/2', '', False, False), ('timeout', '1/2', '', False, False),
])
def test_retry(isolated, monkeypatch, capsys, status, attempt, evidence, write_error, offers):
    state, turn = isolated
    approve(turn, mint())
    charge(lambda *args: result(status))
    fields = {'goal': 'edit the file', 'work': 'draft', 'role': 'coder', 'return': 'artifact',
              'write_paths': ['a.py'], 'checks': ['test -f a.py'], 'attempt': attempt}
    contract = delegation.render_contract(fields, '## Context\nkeep this')
    report = f'status: fail\nroute: claude-high: {status}\n## Last Failure\n{evidence}\n'
    if write_error:
        monkeypatch.setattr(Path, 'write_text', Mock(side_effect=OSError('could not write\nextra line')))
    sys.stdout.write(report)
    sys.stdout.write(gate.retry(contract, report))
    out, err = capsys.readouterr()
    assert out.startswith(report)
    assert f'CODE was spent ({"fail" if status == "ok" else status})' in out
    assert 'rerun requires a new CODE' in out
    assert err.splitlines() == (['spend: could not write the retry contract'] if write_error else [])
    retries = list(state.glob('spend_retry_*.md'))
    assert len(retries) == offers
    if offers:
        retry = delegation.parse(retries[0].read_text(encoding='utf-8'))
        delegation.validate(retry, {'draft'}, {'coder'})
        assert retry['attempt'] == (2, 2)
        assert retry['sections'] == {'Context': 'keep this', 'Last Failure': evidence.replace('## ', '### ')}
        assert str(retries[0]) in out

def test_six_processes_claim_once(isolated, tmp_path):
    _, turn = isolated
    code = mint()
    ctx = multiprocessing.get_context('fork')
    barrier, calls = ctx.Barrier(6), tmp_path / 'calls'

    def call(*args):
        with calls.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write('call\n')
        return result()

    def worker():
        turn[2:4] = ['later', 1001.]
        sys.argv.extend(['--approve', code])
        barrier.wait(timeout=10)
        sys.exit(gate.guarded(lambda: int(charge(call).status != 'ok')))

    procs = [ctx.Process(target=worker, daemon=True) for _ in range(6)]
    for proc in procs:
        proc.start()
    try:
        for proc in procs:
            proc.join(12)
        assert sorted(proc.exitcode for proc in procs) == [0] + [gate.EXIT] * 5
        assert calls.read_text(encoding='utf-8') == 'call\n'
    finally:
        for proc in procs:
            if proc.is_alive():
                proc.terminate()
                proc.join()

@pytest.mark.parametrize('extreme', [True, False])
def test_bypasses_gate_when_off_or_not_extreme(isolated, monkeypatch, extreme):
    state, _ = isolated
    if extreme:
        monkeypatch.setenv('WOS_FEATURES_OFF', 'spend-approval')
    assert gate.live() is not extreme
    row = ROW if extreme else {**ROW, 'trap': ''}
    assert gate.charge(row, Mock(return_value=result()), row['worker'], 'draft this').status == 'ok'
    assert not state.exists()

def test_extreme_matches_catalog():
    extreme = {row['worker'] for row in workers.table(workers.CATALOG) if 'EXTREME COST' in row['trap']}
    assert extreme and {row['worker'] for row in workers.catalog() if plan_route.extreme(row)} == extreme

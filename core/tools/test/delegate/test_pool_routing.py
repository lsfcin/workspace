# Pool-aware chain(), busy exit classification, and rolling 24h --list tests.
import datetime
import os
import sys

import pytest

import workers
from critic import critic_rows
from test_delegation import GOOD, _tool
from test_pools_active import guard, put_record, state as state


def test_chain_skips_every_worker_in_a_busy_pool():
    put_record('free', 'nemotron')
    assert {r['worker'] for r in workers.chain()} == {'neon', 'hydrogen'}


def test_critic_rows_skip_a_busy_pool_even_when_another_worker_occupies_it():
    put_record('agy-3p', 'another-worker')
    author = next(r for r in workers.catalog() if r['worker'] == 'sol')
    assert [r['worker'] for r in critic_rows(author)] == ['hydrogen', 'claude-medium', 'deepseek']


@pytest.mark.parametrize('name', ['codex', 'neon', 'deepseek', 'claude-low', 'local'])
def test_every_adapter_passes_its_catalog_metadata_and_does_not_log_busy(monkeypatch, name):
    row = next(r for r in workers.catalog() if r['worker'] == name)
    monkeypatch.setattr(workers, 'find', lambda harness: '/bin/true')

    def refused(cmd, *, cwd, timeout, **metadata):
        assert metadata == {key: row[key] for key in ('worker', 'pool', 'vendor', 'harness')}
        return guard._refuse('pool busy (quota reached)')

    monkeypatch.setattr(guard, 'spawn', refused)
    assert workers.call(name, 'safe prompt').status == 'busy'
    assert not workers.LOG.exists()


@pytest.mark.parametrize(('message', 'status'), [('temporary failure', 'unknown'), ('quota reached', 'quota')])
def test_only_guard_exit_75_skips_logging(state, monkeypatch, message, status):
    cli = state / 'fake-worker'
    cli.write_text(f'#!/bin/sh\necho "{message}" >&2\nexit 75\n', encoding='utf-8', newline='\n')
    cli.chmod(0o700)
    monkeypatch.setattr(workers, 'find', lambda _: str(cli))
    record = put_record('agy-gemini-flash', 'hydrogen')

    assert workers.call('hydrogen', 'safe prompt').status == 'busy'
    assert not workers.LOG.exists()
    record.unlink()

    assert workers.call('hydrogen', 'safe prompt').status == status
    call, = workers.calls()
    assert call[1] == 'hydrogen' and call[4] == status and message in call[6]


def test_only_refuses_a_busy_pool_even_when_another_worker_occupies_it(monkeypatch, capsys):
    put_record('free', 'nemotron')
    monkeypatch.setattr(sys, 'argv', ['ask', '--only', 'deepseek', '-'])
    monkeypatch.setattr(workers, 'call', lambda *args, **kwargs: pytest.fail('called a busy worker'))
    assert _tool().main() == 75
    assert 'deepseek' in (message := capsys.readouterr().err) and 'pool free is busy' in message


@pytest.mark.parametrize('mode', ['prompt', 'debate', 'answer', 'artifact'])
def test_only_preserves_busy_exit_when_pool_fills_after_selection(mode, state, monkeypatch, capsys):
    tool = _tool()
    prompt = state / 'prompt.md'
    contract = GOOD.replace('read_paths: [a.md]', 'read_paths: []')
    text = contract if mode == 'answer' else 'safe prompt'
    if mode == 'artifact':
        text = contract.replace('return: answer', 'return: artifact')
        monkeypatch.setattr(tool.produce, 'produced',
                            lambda *args, caller: caller('deepseek', 'safe prompt', write=True))
    prompt.write_text(text, encoding='utf-8', newline='\n')
    options = ['--debate'] if mode == 'debate' else []
    monkeypatch.setattr(sys, 'argv', ['ask', '--only', 'deepseek', *options, str(prompt)])
    monkeypatch.setattr(workers, 'call', lambda worker, *a, **kw: workers.Result(worker, 'm', 'busy', 'busy', 0))
    with pytest.raises(SystemExit) as exit_info:
        tool.main()
    assert exit_info.value.code == 75
    assert 'deepseek (pool free)' in capsys.readouterr().err


def test_list_displays_the_pool_state_and_both_call_windows(monkeypatch, capsys):
    put_record('free', 'nemotron')
    put_record('agy-gemini-pro', 'neon', start_time=guard.process_start_time(os.getpid()) + 1)
    now = datetime.datetime.now()
    recent, old = (f'{now - datetime.timedelta(hours=h):%Y-%m-%dT%H:%M}' for h in (1, 25))
    workers.LOG.write_text(f'{recent}\tdeepseek\tm\t-\tok\t7\n'
                           f'{recent}\tdeepseek\tm\t-\ttimeout\t900\n'
                           f'{recent}\tluna\tm\t-\ttimeout\t900\n'
                           f'{old}\tdeepseek\tm\t-\tok\t9\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(workers, 'live', lambda *args: 'ok')
    monkeypatch.setattr(sys, 'argv', ['ask', '--list'])
    assert _tool().main() == 0
    header, *lines = capsys.readouterr().out.splitlines()
    rows = {fields[0]: dict(zip(header.split('\t'), fields, strict=True))
            for line in lines if (fields := line.split('\t'))}
    fields = ('pool', 'in_use', 'calls_24h', 'ok_24h', 'median_24h')
    assert [rows['deepseek'][key] for key in fields] == ['free', 'yes', '2', '50%', '7']
    assert [rows['deepseek'][key] for key in ('calls', 'ok', 'median_s')] == ['3', '67%', '8']
    assert [rows['neon'][key] for key in fields] == ['agy-gemini-pro', '-', '-', '-', '-']
    assert [rows['luna'][key] for key in fields] == ['codex', '-', '1', '0%', '-']

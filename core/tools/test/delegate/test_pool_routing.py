# Pool-aware chain(), busy exit classification, and rolling 24h --list tests.
import datetime
import json
import os
import sys

import pytest

import plan
import pool
import quota
import workers
from critic import critic_rows
from test_delegation import GOOD, _tool
from test_pools_active import guard, put_record, state as state


def fill_pool(pool, worker):
    return [put_record(pool, worker), put_record(pool, 'another-worker')]


def test_chain_skips_every_worker_in_a_busy_pool():
    fill_pool('free', 'nemotron')
    assert {r['worker'] for r in workers.chain()} == {'neon', 'hydrogen'}


def test_critic_rows_skip_a_busy_pool_even_when_another_worker_occupies_it():
    fill_pool('agy-3p', 'some-worker')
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
    record, _ = fill_pool('agy-gemini-flash', 'hydrogen')

    assert workers.call('hydrogen', 'safe prompt').status == 'busy'
    assert not workers.LOG.exists()
    record.unlink()

    assert workers.call('hydrogen', 'safe prompt').status == status
    call, = workers.calls()
    assert call[1] == 'hydrogen' and call[4] == status and message in call[6]


def test_only_refuses_a_busy_pool_even_when_another_worker_occupies_it(monkeypatch, capsys):
    fill_pool('free', 'nemotron')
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
    fill_pool('free', 'nemotron')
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


def test_quota_sampler_updates_5h_and_weekly_preserving_cooldown(tmp_path):
    pools_file = tmp_path / 'pools.tsv'
    pool.save_pools({'agy-gemini-pro': {'window': 'weekly', 'used_pct': '10', 'reset_at': '-',
                     'cooldown_until': '2026-12-16T00:00:00+00:00', 'source': 'seed'}}, pools_file)
    now = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=datetime.timezone.utc)
    payload = json.dumps({'buckets': [
        {'pool': 'gemini-pro', 'weekly': {'used_pct': 25, 'reset_at': '3d'}, '5h': {'used_pct': 90, 'reset_at': '2h'}},
        {'pool': 'flash', 'used_pct': 5, 'reset_at': '5d', 'used_5h_pct': 10, 'reset_5h_at': '4h'},
    ]})
    updated = quota.update_pools(pools_file, runners={'agy': lambda cmd: (0, payload)}, now=now)
    loaded = pool.load_pools(pools_file)
    assert updated['agy-gemini-pro']['cooldown_until'] == '2026-12-16T00:00:00+00:00'
    assert loaded['agy-gemini-pro']['used_5h_pct'] == '90.0'
    assert loaded['agy-gemini-flash']['used_pct'] == '5.0'
    assert loaded['free']['window'] == 'rolling'
    assert pool.is_5h_blocked(loaded['agy-gemini-pro'], now)
    assert not pool.is_5h_blocked(loaded['agy-gemini-pro'], now + datetime.timedelta(hours=3))


def test_plan_choose_respects_slack_5h_parent_and_medium():
    now = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=datetime.timezone.utc)
    step = {'role': 'coder', 'sensitive': False, 'write_paths': []}
    cands = [
        {'worker': 'neon', 'pool': 'agy-gemini-pro', 'vendor': 'google', 'level': 'high', 'cost': 'subscription', 'job': 'coder'},
        {'worker': 'hydrogen', 'pool': 'agy-gemini-flash', 'vendor': 'google', 'level': 'medium', 'cost': 'subscription', 'job': 'coder'},
        {'worker': 'sonnet-agy', 'pool': 'agy-3p', 'vendor': 'anthropic', 'level': 'medium', 'cost': 'subscription', 'job': 'coder'},
    ]
    bench = {'neon': {'code': '95', 'cost_usd': '2.0'}, 'hydrogen': {'code': '80', 'cost_usd': '1.0'}, 'sonnet-agy': {'code': '90', 'cost_usd': '1.5'}}
    pools = {
        'agy-gemini-pro': {'window': 'weekly', 'used_pct': '10', 'reset_at': '-', 'used_5h_pct': '10', 'reset_5h_at': '-'},
        'agy-gemini-flash': {'window': 'weekly', 'used_pct': '20', 'reset_at': '-', 'used_5h_pct': '10', 'reset_5h_at': '-'},
        'agy-3p': {'window': 'weekly', 'used_pct': '80', 'reset_at': '-', 'used_5h_pct': '10', 'reset_5h_at': '-'},
    }
    assert plan.choose_ranked(step, set(), cands, bench, set(), prefer_medium=True,
                              pools=pools, now=now)[0]['worker'] == 'hydrogen'
    pools['agy-gemini-flash']['used_5h_pct'] = '90'
    assert plan.choose_ranked(step, set(), cands, bench, set(), prefer_medium=True,
                              pools=pools, now=now)[0]['worker'] == 'sonnet-agy'
    assert plan.choose_ranked(step, set(), [cands[1]], bench, set(), parent_worker='hydrogen',
                              pools=pools, now=now)[0] == {}


def test_ask_quota_flag_invokes_quota_main(monkeypatch):
    called = []
    monkeypatch.setattr(_tool().quota, 'main', lambda argv: called.append(argv) or 0)
    monkeypatch.setattr(sys, 'argv', ['ask', '--quota'])
    assert _tool().main() == 0 and called == [[]]

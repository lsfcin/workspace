# test_quota_meter.py — unit tests for quota_meter core, atomic cache, CLI, and AGY adapter.
import ast
import fcntl
import json
import re
import signal
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import MagicMock
import pytest
import quota_meter as quota
from conftest import TOOLS, WORKSPACE_ROOT

STAMP = '2026-12-26T16:25:00Z'
NOW = quota.parse_utc(STAMP)
RESET = '2026-12-26T20:46:00Z'
ACCOUNT = quota.Account('agy', 'agy')


def sample(metric='gemini:5h', **changes):
    fields = dict(account_id='agy', provider='agy', group='Gemini Models', metric=metric,
                  kind='remaining_pct', value=81.6, observed_at=STAMP, reset_at=RESET, limit=100)
    return quota.Bucket(**(fields | changes))


def runner_for(payload):
    def run(argv, timeout):
        assert argv == ['agy', 'usage', '--json']
        assert timeout > 0
        return 0, json.dumps(payload), ''
    return run


def test_library_imports_only_stdlib():
    allowed = sys.stdlib_module_names | {p.stem for p in (TOOLS / 'quota_sources').glob('*.py')}
    for py in [TOOLS / 'quota_meter.py', *sorted((TOOLS / 'quota_sources').glob('*.py'))]:
        for node in ast.walk(ast.parse(py.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import): assert {n.name.split('.')[0] for n in node.names} <= allowed
            elif isinstance(node, ast.ImportFrom): assert node.level == 0 and node.module.split('.')[0] in allowed

def test_cli_entrypoint_and_environment(tmp_path, monkeypatch):
    entrypoint, exec_bits = TOOLS / 'quota', stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    assert entrypoint.read_text(encoding='utf-8').splitlines()[0] == (
        '# Usage: core/run tools/quota [--json] [--cache-only] [--account ID] [--timeout SEC] — Universal quota meter')
    assert not entrypoint.read_bytes().startswith(b'#!')
    if not (TOOLS / 'quota_meter.py').stat().st_mode & exec_bits:
        assert not entrypoint.stat().st_mode & exec_bits
    cache = tmp_path / 'quota.json'
    monkeypatch.setenv('WOS_QUOTA_CACHE', str(cache))
    monkeypatch.setenv('WOS_QUOTA_CONFIG', str(tmp_path / 'no-config.json'))
    quota.update_cache(cache, [sample()])
    result = subprocess.run(['core/run', 'tools/quota', '--cache-only', '--json'], cwd=WORKSPACE_ROOT,
                            capture_output=True, encoding='utf-8', timeout=5, check=True)
    found = json.loads(result.stdout)
    assert found['cache_state'] == 'cache'
    assert found['buckets'][0]['observed_at'] == STAMP
    assert found['buckets'][0]['age_s'] == max(0, int((quota.parse_utc(found['generated_at']) - NOW).total_seconds()))


def test_snapshot_schema_and_statuses(tmp_path):
    old = quota.utc_stamp(NOW - timedelta(seconds=901))
    buckets = [sample('expired', reset_at=STAMP), sample('stale', observed_at=old),
               sample('unknown', kind='unknown', value=None, reset_at=STAMP), sample('ok')]
    found = quota.collect([ACCOUNT], cache_path=tmp_path / 'quota.json', now=NOW, providers={'agy': lambda *_: buckets})
    assert set(found) == {'schema_version', 'generated_at', 'cache_state', 'warnings', 'accounts', 'buckets'}
    assert (found['schema_version'], found['generated_at'], found['cache_state'], found['warnings']) == (1, STAMP, 'live', [])
    assert found['accounts'] == [dict(id='agy', provider='agy', auth_ref='native', label='')]
    rows = {b['metric']: b for b in found['buckets']}
    assert set(rows['ok']) == {'account_id', 'provider', 'group', 'metric', 'kind', 'value', 'limit',
                               'observed_at', 'reset_at', 'age_s', 'status', 'detail'}
    assert {name: row['status'] for name, row in rows.items()} == {name: name for name in rows}
    assert rows['stale']['age_s'] == 901 and rows['ok']['age_s'] == 0
    assert quota.bucket_status(sample(observed_at=old), NOW, stale_after_s=901) == 'ok'


@pytest.mark.parametrize('changes', [{'kind': 'bad'}, {'observed_at': '2026-12-26T16:25:00+00:00'},
                                      {'observed_at': '2026-02-30T16:25:00Z'}, {'observed_at': '2026-12-26'}])
def test_bucket_validation(changes):
    with pytest.raises(ValueError):
        sample(**changes)


def test_declarative_registry_parallel_and_custom_provider(tmp_path, monkeypatch):
    config = tmp_path / 'accounts.json'
    entries = [dict(id='agy', provider='agy', label='Principal'),
               dict(id='second', provider='agy', auth_ref='env:SECOND_AGY'),
               dict(id='local', provider='custom', meta={'scope': 'daily'})]
    config.write_text(json.dumps({'accounts': entries}), encoding='utf-8', newline='\n')
    monkeypatch.setenv('WOS_QUOTA_CONFIG', str(config))
    accounts = quota.load_accounts()
    assert [(a.id, a.provider) for a in accounts] == [('agy', 'agy'), ('second', 'agy'), ('local', 'custom')]
    assert accounts[0].label == 'Principal'
    concurrent_agy = Barrier(2)

    def multi_agy(account, timeout):
        assert timeout == 2.0
        concurrent_agy.wait(timeout=1)
        return [sample(account_id=account.id)]

    def custom(account, timeout):
        return [sample('usage', account_id=account.id, provider=account.provider, group=account.meta['scope'],
                       kind='usage_only')]

    found = quota.collect(accounts, cache_path=tmp_path / 'quota.json', timeout=2.0, now=NOW,
                          providers={'agy': multi_agy, 'custom': custom})
    assert not found['warnings']
    assert {(b['account_id'], b['metric']) for b in found['buckets']} == {
        ('agy', 'gemini:5h'), ('second', 'gemini:5h'), ('local', 'usage')}
    assert found['buckets'][-1]['group'] == 'daily'
    assert found['accounts'][1]['auth_ref'] == 'env:SECOND_AGY'
    assert 'meta' not in found['accounts'][-1]
    config.write_text(json.dumps({'accounts': [entries[1], entries[1]]}), encoding='utf-8', newline='\n')
    with pytest.raises(ValueError, match='duplicados'):
        quota.load_accounts()


def test_concurrent_cache_and_cleared_at(tmp_path):
    cache = tmp_path / 'private' / 'quota.json'

    def write(i):
        stamp = quota.utc_stamp(NOW + timedelta(seconds=i))
        _, saved, warning = quota.update_cache(cache, [sample(value=i, observed_at=stamp)], {'agy': stamp})
        assert saved and not warning
        assert json.loads(cache.read_text(encoding='utf-8'))['schema_version'] == 1

    write(0)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, reversed(range(1, 25))))
    write(1)
    newest = quota.utc_stamp(NOW + timedelta(seconds=24))
    state, saved, _ = quota.update_cache(cache, [sample(value=99, observed_at=newest), sample('weekly')])
    assert saved and stat.S_IMODE(cache.stat().st_mode) == 0o600
    assert stat.S_IMODE(cache.parent.stat().st_mode) == 0o700
    assert state['buckets']['agy::gemini:5h']['value'] == 24
    assert state['buckets']['agy::gemini:5h']['observed_at'] == newest
    assert 'agy::weekly' in state['buckets']
    assert state['cleared_at'] == {'agy': newest}


def test_cache_lock_timeout_keeps_disk_and_merges_memory(tmp_path):
    cache = tmp_path / 'quota.json'
    quota.update_cache(cache, [sample()])
    before = cache.read_bytes()
    with cache.with_suffix('.json.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state, saved, warning = quota.update_cache(cache, [sample('another')], lock_timeout=0.01)
    assert not saved and 'lock' in warning
    assert set(state['buckets']) == {'agy::gemini:5h', 'agy::another'}
    assert cache.read_bytes() == before


def test_unwritable_cache_and_read_only_ages(tmp_path):
    path = tmp_path / 'file'
    path.write_text('', encoding='utf-8', newline='\n')
    found = quota.collect([ACCOUNT], cache_path=path / 'quota.json', now=NOW,
                          providers={'agy': lambda *_: [sample()]})
    assert found['cache_state'] == 'read_only' and found['warnings'] and json.dumps(found)
    assert '[read-only]' in quota.render_human(found)
    cache = tmp_path / 'readonly' / 'quota.json'
    quota.update_cache(cache, [sample()])
    cache.with_suffix('.json.lock').unlink()
    cache.parent.chmod(0o500)
    try:
        found = quota.collect([ACCOUNT], cache_path=cache, cache_only=True, now=NOW + timedelta(seconds=901),
                              providers={'agy': lambda *_: pytest.fail('cache-only fetched AGY')})
    finally:
        cache.parent.chmod(0o700)
    assert not cache.with_suffix('.json.lock').exists()
    assert found['cache_state'] == 'cache' and not found['warnings']
    assert (found['buckets'][0]['age_s'], found['buckets'][0]['status']) == (901, 'stale')


def test_agy_real_shape_and_tsv():
    names = ('Gemini Models', 'Claude and GPT models')
    windows = ('weekly', '5h')
    resets = ('2026-12-28T13:50:26Z', RESET)
    groups = [{'name': name, 'buckets': [
        dict(id=f'{key}-{win}', window=win, remaining_fraction=fraction, reset_time=reset)
        for win, fraction, reset in zip(windows, fractions, resets)]}
        for name, key, fractions in zip(names, ('gemini', '3p'), ((.3821, .8156), (.4523, .9229)))]
    payload = {'status': 'SUCCESS', 'command': {'name': 'usage', 'data': {'groups': groups}}}
    found = quota.fetch_agy(ACCOUNT, 2.0, runner_for(payload))
    assert [(b.group, b.metric, b.value, b.reset_at) for b in found] == [
        (names[0], 'gemini:weekly', 38.2, resets[0]), (names[0], 'gemini:5h', 81.6, resets[1]),
        (names[1], '3p:weekly', 45.2, resets[0]), (names[1], '3p:5h', 92.3, resets[1])]
    assert all(b.kind == 'remaining_pct' and b.limit == 100 for b in found)
    tsv = f'Group\tWindow\tQuota\tReset\nGemini Models\t5-Hour\t82%\t{RESET}\nNew Family\t7d\t38%\t{resets[0]}'
    assert [(b.metric, b.value, b.reset_at) for b in quota.fetch_agy(ACCOUNT, 2.0, runner_for({'response': tsv}))] == [
        ('gemini:5h', 82, RESET), ('new-family:weekly', 38, resets[0])]


@pytest.mark.parametrize('has_cache', [False, True])
def test_timeout_signals_group_then_falls_back(tmp_path, monkeypatch, has_cache):
    proc = MagicMock(pid=123)
    proc.communicate.side_effect = [subprocess.TimeoutExpired(['agy'], 0.5), ('', '')]
    popen, killpg = MagicMock(), MagicMock()
    popen.return_value.__enter__.return_value = proc
    monkeypatch.setattr(quota.subprocess, 'Popen', popen)
    monkeypatch.setattr(quota.os, 'killpg', killpg)
    cache = tmp_path / 'quota.json'
    if has_cache:
        quota.update_cache(cache, [sample()])
    later = NOW + timedelta(seconds=45)
    found = quota.collect([ACCOUNT], cache_path=cache, now=later, timeout=0.5)
    assert popen.call_args.kwargs['start_new_session'] is True
    killpg.assert_called_once_with(123, signal.SIGKILL)
    assert proc.communicate.call_count == 2
    row = found['buckets'][0]
    assert (row['status'], row['age_s'], row['observed_at']) == (
        ('ok', 45, STAMP) if has_cache else ('unknown', 0, quota.utc_stamp(later)))
    assert found['cache_state'] == 'offline' and 'Tempo de coleta' in found['warnings'][0]


def test_human_formats_priorities_and_redaction(tmp_path, monkeypatch, capsys):
    secrets = ['sk-' + 'synthetic-example', 'Bearer ' + 'synthetic.example', 'AIza' + 'synthetic-example',
               'ghp_' + 'synthetic-example', 'sample' + '@example.invalid', 'password=' + 'synthetic-example']
    detail = 'Falha: ' + ', '.join(secrets)
    assert not any(secret in quota.sanitize_detail(detail) for secret in secrets)
    with pytest.raises(ValueError, match='auth_ref'):
        quota.Account('bad', 'agy', auth_ref=secrets[0])
    data = [sample(detail=detail), sample('gemini:weekly', value=38.2, reset_at='2026-12-28T13:25:00Z'),
            sample('zero', group='Zero', value=0), sample('expired', group='Vencido', reset_at=STAMP),
            sample('unknown', group='Sem dados', kind='unknown', value=None),
            sample('usd', group='Saldo', kind='balance_usd', value=3.5),
            sample('reqs', group='Franquia', kind='remaining_requests', value=22),
            sample('used', group='Uso', kind='usage_only', value=5)]
    cache = tmp_path / 'quota.json'
    config = tmp_path / 'missing'
    monkeypatch.setitem(quota.PROVIDERS, 'agy', lambda *_: data)
    assert quota.main(['--cache', str(cache), '--config', str(config), '--json']) == 0
    stdout = capsys.readouterr().out
    assert '[redigido]' in stdout
    assert not any(secret in stdout + cache.read_text(encoding='utf-8') for secret in secrets)
    found = quota.collect([ACCOUNT], cache_path=cache, now=NOW, cache_only=True)
    rendered = quota.render_human(found)
    assert re.match(r'Quota — \d{4}-\d\d-\d\d \d\d:\d\d \([+-]\d\d:\d\d\) \[cache\]', rendered)
    assert all(rendered.index(group) < rendered.index('Gemini Models') for group in ('Sem dados', 'Vencido', 'Zero'))
    for text in ('82% (5h) · 38% (7d)', '4h21m / 1d21h', '0%', '3.50 USD', '22 reqs', '5 (uso)', 'vencido', 'desconhecido'):
        assert text in rendered
    assert not any(secret in rendered for secret in secrets)
    def failed(*_):
        raise ValueError(detail)
    fallback = quota.collect([ACCOUNT], cache_path=tmp_path / 'empty.json', providers={'agy': failed}, now=NOW)
    assert not any(secret in json.dumps(fallback) + quota.render_human(fallback) for secret in secrets)

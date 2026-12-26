# test_quota_codex.py — unit tests for Codex live JSON-RPC adapter, JSONL fallback, and universal render.
import ast
import json
import os
import sys
from datetime import timedelta

import pytest
import quota_codex
import quota_meter as quota
from conftest import TOOLS

NOW = quota.parse_utc('2026-12-26T18:00:00Z')
ACCOUNT = quota.Account('codex', 'codex', label='Codex')


def test_codex_module_imports_only_stdlib_and_model():
    py = TOOLS / 'quota_sources' / 'quota_codex.py'
    allowed = sys.stdlib_module_names | {'quota_model'}
    for node in ast.walk(ast.parse(py.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            assert {n.name.split('.')[0] for n in node.names} <= allowed
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module.split('.')[0] in allowed


def test_live_parsing_multi_limit_credits_and_no_account_leak(tmp_path):
    secret_id = 'acc_secret@example.com'
    payload = {
        'accountId': secret_id,
        'rateLimitsByLimitId': {
            'codex': {
                'limitId': 'codex', 'planType': 'pro', 'accountId': secret_id,
                'primary': {'usedPercent': 20, 'windowDurationMins': 300, 'resetsAt': 1798315200},
                'secondary': {'usedPercent': 45, 'windowDurationMins': 10080, 'resetsAt': 1798480800},
                'credits': {'hasCredits': True, 'unlimited': False, 'balance': 3.48},
            },
            'codex_spark': {
                'limitId': 'codex_spark', 'planType': 'pro',
                'primary': {'usedPercent': 0, 'windowDurationMins': 120, 'resetsAt': 1798311600},
                'credits': {'unlimited': True},
            },
        },
    }
    buckets = quota_codex.fetch_codex(ACCOUNT, 2.0, runner=lambda _t: payload, sessions_dir=tmp_path, now=NOW)
    by_key = {(b.group, b.metric): b for b in buckets}
    assert by_key[('pro (codex)', '5h')].value == 80.0
    assert by_key[('pro (codex)', '5h')].reset_at == '2026-12-26T20:00:00Z'
    assert by_key[('pro (codex)', 'weekly')].value == 55.0
    assert by_key[('pro (codex)', 'credits')].kind == 'balance_usd'
    assert by_key[('pro (codex)', 'credits')].value == 3.48
    assert by_key[('pro (codex_spark)', '2h')].value == 100.0
    assert by_key[('pro (codex_spark)', 'credits')].kind == 'usage_only'
    assert by_key[('pro (codex_spark)', 'credits')].detail == 'unlimited'
    for b in buckets:
        assert secret_id not in repr(b)


def test_live_jsonrpc_notifications_skipped(tmp_path, monkeypatch):
    script = (
        'import json, sys\n'
        'for line in sys.stdin:\n'
        '    msg = json.loads(line)\n'
        '    if msg.get("id") == 1:\n'
        '        print("not-json", flush=True)\n'
        '        print(json.dumps({"jsonrpc":"2.0","method":"notify","params":{}}), flush=True)\n'
        '        print(json.dumps({"jsonrpc":"2.0","id":1,"result":{}}), flush=True)\n'
        '    elif msg.get("id") == 2:\n'
        '        print(json.dumps({"jsonrpc":"2.0","id":None,"method":"tick"}), flush=True)\n'
        '        print(json.dumps({"jsonrpc":"2.0","id":2,"result":{"rateLimits":{'
        '"limitId":"codex","primary":{"usedPercent":10,"windowDurationMins":300}}}}), flush=True)\n'
    )
    monkeypatch.setattr(quota_codex, '_CODEX_CMD', [sys.executable, '-u', '-c', script])
    buckets = quota_codex.fetch_codex(ACCOUNT, 2.0, sessions_dir=tmp_path, now=NOW)
    assert len(buckets) == 1
    assert (buckets[0].metric, buckets[0].value, buckets[0].detail) == ('5h', 90.0, 'live')


def test_real_subprocess_timeout_kills_process_and_falls_back(tmp_path, monkeypatch):
    pid_file = tmp_path / 'child.pid'
    script = f'import pathlib, time; pathlib.Path({str(pid_file)!r}).write_text(str(__import__("os").getpid())); time.sleep(30)'
    monkeypatch.setattr(quota_codex, '_CODEX_CMD', [sys.executable, '-c', script])
    session = tmp_path / 'sessions' / '2026' / 's.jsonl'
    session.parent.mkdir(parents=True)
    session.write_text(json.dumps({
        'timestamp': '2026-12-24T22:23:20Z',
        'payload': {'rate_limits': {'limit_id': 'codex', 'primary': {'used_percent': 25, 'window_minutes': 300}}},
    }) + '\n', encoding='utf-8', newline='\n')
    buckets = quota_codex.fetch_codex(ACCOUNT, 0.25, sessions_dir=tmp_path / 'sessions', now=NOW)
    assert pid_file.exists()
    child_pid = int(pid_file.read_text(encoding='utf-8'))
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)
    assert len(buckets) == 1
    assert (buckets[0].value, buckets[0].observed_at, buckets[0].detail) == (75.0, '2026-12-24T22:23:20Z', 'jsonl-fallback')


def test_jsonl_fallback_picks_newest_per_limit_and_ignores_corrupt(tmp_path):
    sdir = tmp_path / 'sessions'
    sdir.mkdir()
    f1 = sdir / 'a.jsonl'
    f2 = sdir / 'b.jsonl'
    f1.write_text('\n'.join([
        '{bad-json',
        json.dumps({'payload': {'rate_limits': {'limit_id': 'codex'}}}),  # timeless -> skip
        json.dumps({'timestamp': '2026-12-24T10:00:00Z',
                    'rate_limits': {'limit_id': 'codex', 'primary': {'used_percent': 90, 'window_minutes': 300}}}),
        json.dumps({'timestamp': '2026-12-25T12:00:00Z',
                    'payload': {'rate_limits': {'limit_id': 'other', 'primary': {'used_percent': 15, 'window_minutes': 300}}}}),
    ]) + '\n', encoding='utf-8', newline='\n')
    f2.write_text(json.dumps({
        'timestamp': '2026-12-24T22:23:20Z',
        'payload': {'rate_limits': {'limit_id': 'codex', 'plan_type': 'plus',
                                    'primary': {'used_percent': 40, 'window_minutes': 300}}},
    }) + '\n', encoding='utf-8', newline='\n')
    buckets = quota_codex.fetch_codex(ACCOUNT, 1.0, runner=lambda _t: None, sessions_dir=sdir, now=NOW)
    by_group = {b.group: b for b in buckets}
    assert by_group['plus (codex)'].value == 60.0
    assert by_group['plus (codex)'].observed_at == '2026-12-24T22:23:20Z'
    assert by_group['other'].value == 85.0
    assert by_group['other'].observed_at == '2026-12-25T12:00:00Z'


def test_unavailable_returns_unknown_bucket(tmp_path):
    buckets = quota_codex.fetch_codex(ACCOUNT, 1.0, runner=lambda _t: None, sessions_dir=tmp_path / 'none', now=NOW)
    assert len(buckets) == 1
    assert (buckets[0].kind, buckets[0].value, buckets[0].detail) == ('unknown', None, 'codex unavailable')


def test_collect_readonly_cache_and_render_all_five_kinds(tmp_path):
    cache = tmp_path / 'ro' / 'quota.json'
    old = quota.utc_stamp(NOW - timedelta(hours=67))  # 2d19h
    sample_buckets = [
        quota.Bucket('codex', 'codex', 'pro (codex)', '5h', 'remaining_pct', 100.0, old, detail='jsonl-fallback'),
        quota.Bucket('codex', 'codex', 'pro (codex)', 'weekly', 'remaining_pct', 55.0, old, detail='jsonl-fallback'),
        quota.Bucket('codex', 'codex', 'Saldo', 'credits', 'balance_usd', 3.48, quota.utc_stamp(NOW), limit=15.0),
        quota.Bucket('codex', 'codex', 'Franquia', 'reqs', 'remaining_requests', 1000, quota.utc_stamp(NOW), limit=1000),
        quota.Bucket('codex', 'codex', 'Unlimited', 'unlimited:credits', 'usage_only', 0.0, quota.utc_stamp(NOW), detail='unlimited'),
        quota.Bucket('codex', 'codex', 'Blocked', 'blocked:5h', 'remaining_pct', 0.0, quota.utc_stamp(NOW)),
        quota.Bucket('codex', 'codex', 'Sem dados', 'status', 'unknown', None, quota.utc_stamp(NOW)),
    ]
    quota.update_cache(cache, sample_buckets)
    cache.with_suffix('.json.lock').unlink()
    cache.parent.chmod(0o500)
    try:
        snap = quota.collect([ACCOUNT], cache_path=cache, cache_only=True, now=NOW)
    finally:
        cache.parent.chmod(0o700)
    rendered = quota.render_human(snap)
    for text in ('100% (5h) · 55% (7d)', '3.48 USD', '1000 reqs', 'unlimited', '0% (5h)', 'desconhecido'):
        assert text in rendered
    assert rendered.index('Blocked') < rendered.index('pro (codex)')
    assert rendered.index('Sem dados') < rendered.index('pro (codex)')

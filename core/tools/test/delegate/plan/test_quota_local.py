# Zero-token local quota readers (Codex JSONL, Claude statusLine) and quota_log.tsv tests.
import datetime as dt
import json

import pool
import quota


def _codex_event(ts, primary=None, secondary=None, event_type='token_count'):
    payload = {'type': event_type}
    if event_type == 'token_count':
        payload['rate_limits'] = {'primary': primary, 'secondary': secondary}
    return json.dumps({'timestamp': ts, 'type': 'event_msg', 'payload': payload})


def test_sample_codex_parses_latest_rate_limits_and_skips_null(tmp_path):
    sessions = tmp_path / 'sessions' / '2026' / '12' / '17'
    sessions.mkdir(parents=True)
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    r5h, r7d = 1797526800, 1797958800

    (sessions / 'rollout-1.jsonl').write_text('\n'.join([
        'not json',
        json.dumps({'timestamp': '2026-12-17T10:00:00Z', 'type': 'session_meta', 'payload': {}}),
        _codex_event('2026-12-17T10:30:00Z',
                     primary={'used_percent': 10.0, 'window_minutes': 300, 'resets_at': r5h - 3600},
                     secondary={'used_percent': 20.0, 'window_minutes': 10080, 'resets_at': r7d - 3600}),
        _codex_event('2026-12-17T11:00:00Z',
                     primary={'used_percent': 35.5, 'window_minutes': 300, 'resets_at': r5h},
                     secondary={'used_percent': 62.0, 'window_minutes': 10080, 'resets_at': r7d}),
        _codex_event('2026-12-17T11:05:00Z', primary=None, secondary=None),
    ]) + '\n', encoding='utf-8', newline='\n')

    res = quota.sample_codex(tmp_path / 'sessions', now=now)
    assert set(res) == {'codex'}
    row = res['codex']
    assert row['source'] == 'codex-session'
    assert row['used_5h_pct'] == 35.5
    assert row['reset_5h_at'] == dt.datetime.fromtimestamp(r5h, tz=dt.timezone.utc).isoformat()
    assert row['used_pct'] == 62.0
    assert row['reset_at'] == dt.datetime.fromtimestamp(r7d, tz=dt.timezone.utc).isoformat()
    assert row['sampled_at'] == now.isoformat()


def test_sample_codex_missing_or_empty_dir(tmp_path):
    assert quota.sample_codex(tmp_path / 'missing') == {}
    empty = tmp_path / 'empty'
    empty.mkdir()
    (empty / 'a.jsonl').write_text('{}\n', encoding='utf-8', newline='\n')
    assert quota.sample_codex(empty) == {}


def test_sample_claude_statusline_parses_and_uses_env(tmp_path, monkeypatch):
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    qfile = tmp_path / 'statusline-quota.json'
    qfile.write_text(json.dumps({
        'rate_limits': {
            'five_hour': {'used_percentage': 23.5, 'resets_at': 1797526800},
            'seven_day': {'used_percentage': 41.2, 'resets_at': '2026-12-22T00:00:00Z'},
        }
    }), encoding='utf-8', newline='\n')
    monkeypatch.setenv('WOS_CLAUDE_QUOTA_PATH', str(qfile))

    res = quota.sample_claude_statusline(now=now)
    assert set(res) == {'claude-code'}
    row = res['claude-code']
    assert row['source'] == 'claude-statusline'
    assert row['used_5h_pct'] == 23.5
    assert row['reset_5h_at'] == dt.datetime.fromtimestamp(1797526800, tz=dt.timezone.utc).isoformat()
    assert row['used_pct'] == 41.2
    assert row['reset_at'] == '2026-12-22T00:00:00+00:00'

    qfile.write_text(json.dumps({'5h': {'used_pct': 12, 'reset_at': '2h'},
                                 'weekly': {'used_pct': 50, 'reset_at': '3d'}}), encoding='utf-8', newline='\n')
    alt = quota.sample_claude_statusline(qfile, now=now)['claude-code']
    assert (alt['used_5h_pct'], alt['used_pct']) == (12.0, 50.0)


def test_sample_claude_statusline_missing_or_invalid(tmp_path, monkeypatch):
    missing = tmp_path / 'missing.json'
    monkeypatch.setenv('WOS_CLAUDE_QUOTA_PATH', str(missing))
    assert quota.sample_claude_statusline() == {}
    missing.write_text('{bad json', encoding='utf-8', newline='\n')
    assert quota.sample_claude_statusline(missing) == {}


def test_update_pools_wires_local_readers_and_appends_quota_log(tmp_path):
    pools_file = tmp_path / 'pools.tsv'
    log_file = tmp_path / 'quota_log.tsv'
    pool.save_pools({
        'codex': {'window': 'weekly', 'used_pct': '0', 'reset_at': '-',
                  'cooldown_until': '2026-12-18T00:00:00+00:00', 'source': 'seed'},
    }, pools_file)

    codex_dir = tmp_path / 'codex'
    codex_dir.mkdir()
    (codex_dir / 's.jsonl').write_text(_codex_event(
        '2026-12-17T11:55:00Z',
        primary={'used_percent': 15.0, 'window_minutes': 300, 'resets_at': 1797526800},
        secondary={'used_percent': 30.0, 'window_minutes': 10080, 'resets_at': 1797958800},
    ) + '\n', encoding='utf-8', newline='\n')

    claude_file = tmp_path / 'claude.json'
    claude_file.write_text(json.dumps({
        'rate_limits': {'five_hour': {'used_percentage': 18.0, 'resets_at': 1797526800},
                        'seven_day': {'used_percentage': 44.0, 'resets_at': 1797958800}}
    }), encoding='utf-8', newline='\n')

    t1 = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    updated = quota.update_pools(pools_file, runners={'agy': lambda cmd: (1, '')},
                                 now=t1, codex_dir=codex_dir, claude_path=claude_file)
    assert updated['codex']['cooldown_until'] == '2026-12-18T00:00:00+00:00'
    assert updated['codex']['source'] == 'codex-session'
    assert updated['claude-code']['source'] == 'claude-statusline'

    loaded = pool.load_pools(pools_file)
    assert loaded['codex']['used_5h_pct'] == '15.0'
    assert loaded['claude-code']['used_pct'] == '44.0'

    t2 = t1 + dt.timedelta(minutes=5)
    quota.update_pools(pools_file, runners={'agy': lambda cmd: (1, '')},
                       now=t2, codex_dir=codex_dir, claude_path=claude_file)

    lines = log_file.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'sampled_at\tpool\tused_pct\treset_at\tused_5h_pct\treset_5h_at\tsource'
    rows = pool.read_table(log_file)
    assert len(rows) == 4
    assert [(r['sampled_at'], r['pool'], r['source']) for r in rows] == [
        (t1.isoformat(), 'claude-code', 'claude-statusline'),
        (t1.isoformat(), 'codex', 'codex-session'),
        (t2.isoformat(), 'claude-code', 'claude-statusline'),
        (t2.isoformat(), 'codex', 'codex-session'),
    ]


def test_expired_windows_are_dropped_and_cleared(tmp_path):
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    past_5h = int(dt.datetime(2026, 12, 17, 2, 12, tzinfo=dt.timezone.utc).timestamp())
    past_7d = int(dt.datetime(2026, 11, 5, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    future_7d = int(dt.datetime(2026, 12, 22, 0, 0, tzinfo=dt.timezone.utc).timestamp())

    codex_dir = tmp_path / 'codex'
    codex_dir.mkdir()
    (codex_dir / 'old.jsonl').write_text(_codex_event(
        '2026-12-17T01:00:00Z',
        primary={'used_percent': 77.0, 'window_minutes': 300, 'resets_at': past_5h},
        secondary={'used_percent': 100.0, 'window_minutes': 10080, 'resets_at': past_7d},
    ) + '\n', encoding='utf-8', newline='\n')
    assert quota.sample_codex(codex_dir, now=now) == {}

    qfile = tmp_path / 'statusline.json'
    qfile.write_text(json.dumps({
        'rate_limits': {'five_hour': {'used_percentage': 77.0, 'resets_at': past_5h}}
    }), encoding='utf-8', newline='\n')
    assert quota.sample_claude_statusline(qfile, now=now) == {}

    (codex_dir / 'old.jsonl').write_text(_codex_event(
        '2026-12-17T01:00:00Z',
        primary={'used_percent': 77.0, 'window_minutes': 300, 'resets_at': past_5h},
        secondary={'used_percent': 40.0, 'window_minutes': 10080, 'resets_at': future_7d},
    ) + '\n', encoding='utf-8', newline='\n')
    partial = quota.sample_codex(codex_dir, now=now)['codex']
    assert partial['used_5h_pct'] == '-' and partial['reset_5h_at'] == '-'
    assert partial['used_pct'] == 40.0

    stale = {'codex': {'window': 'weekly', 'used_pct': '100.0', 'reset_at': '2026-11-05T00:00:00+00:00',
                       'used_5h_pct': '77.0', 'reset_5h_at': '2026-12-17T02:12:00+00:00', 'source': 'codex-session'}}
    (codex_dir / 'old.jsonl').unlink()
    merged = quota.sample_all(stale, now=now, codex_dir=codex_dir, claude_path=tmp_path / 'missing.json')
    assert merged['codex']['used_pct'] == '0' and merged['codex']['reset_at'] == '-'
    assert merged['codex']['used_5h_pct'] == '-' and merged['codex']['reset_5h_at'] == '-'


def test_sample_codex_survives_invalid_utf8(tmp_path):
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    future_5h = int((now + dt.timedelta(hours=3)).timestamp())
    codex_dir = tmp_path / 'codex'
    codex_dir.mkdir()
    valid = _codex_event('2026-12-17T11:00:00Z', primary={'used_percent': 25.0, 'window_minutes': 300, 'resets_at': future_5h})
    (codex_dir / 'partial.jsonl').write_bytes(valid.encode('utf-8') + b'\n{"broken": "\xff\xfe')
    res = quota.sample_codex(codex_dir, now=now)
    assert res['codex']['used_5h_pct'] == 25.0


def test_parse_reset_does_not_treat_small_digits_or_compact_dates_as_epoch():
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    assert quota.parse_reset('3', now=now) == '-'
    assert quota.parse_reset('20261218', now=now) == '2026-12-18T00:00:00+00:00'
    assert quota.parse_reset(1797526800, now=now) == '2026-12-17T17:00:00+00:00'
    assert quota.parse_reset('1797526800', now=now) == '2026-12-17T17:00:00+00:00'
    parsed = quota.parse_snapshot('codex: 5h 95% resets in 3 days', now=now)['codex']
    assert parsed['reset_5h_at'] == '-'


def test_partial_snapshot_preserves_other_window(tmp_path):
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
    r5h = int((now + dt.timedelta(hours=4)).timestamp())
    r7d = (now + dt.timedelta(days=3)).isoformat()
    codex_dir = tmp_path / 'codex'
    codex_dir.mkdir()
    (codex_dir / 's.jsonl').write_text(_codex_event(
        '2026-12-17T11:55:00Z',
        primary={'used_percent': 33.0, 'window_minutes': 300, 'resets_at': r5h},
    ) + '\n', encoding='utf-8', newline='\n')
    pools = {'codex': {'window': 'weekly', 'used_pct': '42.0', 'reset_at': r7d,
                       'used_5h_pct': '10.0', 'reset_5h_at': '-', 'source': 'codex-session'}}
    merged = quota.sample_all(pools, now=now, codex_dir=codex_dir, claude_path=tmp_path / 'missing.json')
    assert merged['codex']['used_5h_pct'] == 33.0
    assert merged['codex']['used_pct'] == '42.0' and merged['codex']['reset_at'] == r7d

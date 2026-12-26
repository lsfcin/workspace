# test_quota_meter_edges.py — edge-case tests for quota_meter (naive now, corrupt cache, duplicate IDs, non-dict merge).
from datetime import datetime

import pytest

import quota_meter as quota

STAMP = '2026-12-26T16:25:00Z'
NOW = quota.parse_utc(STAMP)
ACCOUNT = quota.Account('agy', 'agy')


def _bucket(**changes):
    base = dict(account_id='agy', provider='agy', group='Gemini Models', metric='gemini:5h',
                kind='remaining_pct', value=80.0, observed_at=STAMP, reset_at='2026-12-26T20:46:00Z', limit=100)
    return quota.Bucket(**(base | changes))


def test_naive_now_handled_in_bucket_status_and_collect(tmp_path):
    naive = datetime(2026, 12, 26, 16, 25, 0)
    assert quota.bucket_status(_bucket(), naive) == 'ok'
    found = quota.collect([ACCOUNT], cache_path=tmp_path / 'q.json', now=naive, providers={'agy': lambda *_: [_bucket()]})
    assert found['generated_at'] == STAMP and found['buckets'][0]['status'] == 'ok'


def test_corrupt_and_incompatible_cache_surface_warning(tmp_path):
    bad = tmp_path / 'bad.json'
    bad.write_text('{not json', encoding='utf-8', newline='\n')
    snap = quota.collect([ACCOUNT], cache_path=bad, cache_only=True, now=NOW)
    assert any('corrompido' in w.lower() for w in snap['warnings'])

    wrong = tmp_path / 'wrong.json'
    wrong.write_text('{"schema_version": 99, "buckets": {}}', encoding='utf-8', newline='\n')
    snap2 = quota.collect([ACCOUNT], cache_path=wrong, cache_only=True, now=NOW)
    assert any('versão' in w.lower() for w in snap2['warnings'])


def test_collect_rejects_duplicate_account_ids(tmp_path):
    with pytest.raises(ValueError, match='duplicados'):
        quota.collect([ACCOUNT, ACCOUNT], cache_path=tmp_path / 'q.json', cache_only=True, now=NOW)


def test_merge_cache_state_handles_non_dict_inputs():
    assert quota.merge_cache_state('invalid', [])['buckets'] == {}  # type: ignore[arg-type]
    merged = quota.merge_cache_state({'buckets': 'bad', 'cleared_at': 123}, [_bucket()])
    assert 'agy::gemini:5h' in merged['buckets'] and merged['cleared_at'] == {}


def test_cli_git_mode_when_tracked():
    import subprocess
    from conftest import WORKSPACE_ROOT
    staged = subprocess.run(['git', 'ls-files', '-s', 'core/tools/quota'], cwd=WORKSPACE_ROOT,
                            capture_output=True, encoding='utf-8', check=False).stdout.strip()
    if staged:
        assert staged.startswith('100644 ')

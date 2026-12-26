# test_quota_providers.py — unit tests for OpenRouter, Ollama Cloud, and OpenCode quota adapters.
import ast
import json
import sys

import pytest
import quota_meter as quota
import quota_ollama
import quota_opencode
import quota_openrouter
from conftest import TOOLS

NOW = quota.parse_utc('2026-12-26T18:00:00Z')
OR_ACCT = quota.Account('openrouter', 'openrouter', label='OpenRouter')
OL_ACCT = quota.Account('ollama-cloud', 'ollama-cloud', label='Ollama Cloud')
OC_ACCT = quota.Account('opencode', 'opencode', label='OpenCode')


@pytest.mark.parametrize('mod,extra', [
    ('quota_http.py', {'quota_model'}),
    ('quota_openrouter.py', {'quota_model', 'quota_http'}),
    ('quota_ollama.py', {'quota_model', 'quota_http'}),
    ('quota_opencode.py', {'quota_model', 'quota_agy'}),
])
def test_provider_modules_only_import_stdlib_and_allowed(mod, extra):
    py = TOOLS / 'quota_sources' / mod
    allowed = sys.stdlib_module_names | extra
    for node in ast.walk(ast.parse(py.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            assert {n.name.split('.')[0] for n in node.names} <= allowed
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module.split('.')[0] in allowed


def test_openrouter_dedup_partial_failure_and_no_secret_leak(tmp_path):
    secret_a, secret_b = 'sk-or-secret-alpha-111', 'sk-or-secret-beta-222'
    uid, ws_id = 'user_secret_999', 'ws_secret_888'
    auth_file = tmp_path / 'auth.json'
    auth_file.write_text(json.dumps({'openrouter': {'key': secret_a}}), encoding='utf-8', newline='\n')
    env = {'OPENROUTER_CLAUDE': secret_b}

    def http_get(url, headers, timeout):
        assert timeout == 3.0
        tok = headers['Authorization'].removeprefix('Bearer ')
        if url.endswith('/auth/key'):
            if tok == secret_a:
                return {'data': {
                    'creator_user_id': uid, 'workspace_id': ws_id, 'usage': 1.5,
                    'limit': 10.0, 'limit_remaining': 8.5,
                    'free_model_daily_requests': {'used': 5, 'limit': 50, 'remaining': 45},
                }}
            return {'data': {'creator_user_id': uid, 'workspace_id': ws_id, 'usage': 2.345, 'limit': None, 'limit_remaining': None}}
        return {'data': {'total_credits': 25.0, 'total_usage': 4.25}}

    buckets = quota_openrouter.fetch_openrouter(OR_ACCT, 3.0, http_get=http_get, env=env, opencode_auth_path=auth_file, now=NOW)
    by_gm = {(b.group, b.metric): b for b in buckets}
    assert by_gm[('conta (2 chaves)', 'credits')].kind == 'balance_usd'
    assert by_gm[('conta (2 chaves)', 'credits')].value == 20.75
    assert by_gm[('conta (2 chaves)', 'credits')].limit == 25.0
    assert by_gm[('conta (2 chaves)', 'free_daily')].kind == 'remaining_requests'
    assert by_gm[('conta (2 chaves)', 'free_daily')].value == 45.0
    assert by_gm[('chave:opencode', 'opencode:key_limit')].value == 8.5
    assert by_gm[('chave:OPENROUTER_CLAUDE', 'OPENROUTER_CLAUDE:key_usage')].kind == 'usage_only'
    assert by_gm[('chave:OPENROUTER_CLAUDE', 'OPENROUTER_CLAUDE:key_usage')].value == 2.345
    assert len([b for b in buckets if b.metric == 'credits']) == 1

    cache = tmp_path / 'quota.json'
    snap = quota.collect([OR_ACCT], cache_path=cache, now=NOW, providers={'openrouter': lambda *_: buckets})
    assert {b['group'] for b in snap['buckets']} >= {'conta (2 chaves)', 'chave:opencode', 'chave:OPENROUTER_CLAUDE'}
    blob = json.dumps(snap) + quota.render_human(snap) + cache.read_text(encoding='utf-8')
    for forbidden in (secret_a, secret_b, uid, ws_id):
        assert forbidden not in blob

    def partial_fail(url, headers, timeout):
        if secret_b in headers['Authorization']:
            raise RuntimeError(f'401 for {secret_b} in {ws_id}')
        return http_get(url, headers, timeout)

    partial = quota_openrouter.fetch_openrouter(OR_ACCT, 3.0, http_get=partial_fail, env=env, opencode_auth_path=auth_file, now=NOW)
    p_map = {(b.group, b.metric): b for b in partial}
    assert p_map[('conta', 'credits')].value == 20.75
    assert p_map[('chave:opencode', 'opencode:key_limit')].value == 8.5
    assert p_map[('chave:OPENROUTER_CLAUDE', 'OPENROUTER_CLAUDE:status')].kind == 'unknown'
    assert p_map[('chave:OPENROUTER_CLAUDE', 'OPENROUTER_CLAUDE:status')].detail == 'auth/key unavailable'
    assert secret_b not in repr(partial) and ws_id not in repr(partial)


def test_openrouter_multiple_accounts_and_auth_refs(tmp_path):
    secret_a, secret_b = 'sk-or-acc1', 'sk-or-acc2'
    env = {'OPENROUTER_A': secret_a, 'OPENROUTER_B': secret_b}

    def multi_http(url, headers, _timeout):
        tok = headers['Authorization'].removeprefix('Bearer ')
        is_a = tok == secret_a
        if url.endswith('/auth/key'):
            return {'data': {'creator_user_id': 'u1' if is_a else 'u2', 'usage': 1.0, 'limit': None, 'limit_remaining': None}}
        return {'data': {'total_credits': 10.0 if is_a else 20.0, 'total_usage': 1.0}}

    buckets = quota_openrouter.fetch_openrouter(OR_ACCT, 2.0, http_get=multi_http, env=env, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    credits = [b for b in buckets if b.metric.endswith('credits')]
    assert [(b.group, b.value) for b in credits] == [('conta #1 (1 chaves)', 9.0), ('conta #2 (1 chaves)', 19.0)]
    assert 'u1' not in repr(buckets) and 'u2' not in repr(buckets)

    missing = quota_openrouter.fetch_openrouter(OR_ACCT, 2.0, env={}, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    assert len(missing) == 1 and missing[0].kind == 'unknown' and missing[0].detail == 'no openrouter key'

    seg = tmp_path / 'segredos.env'
    seg.write_text(f'OPENROUTER_SEG="{secret_a}"\n', encoding='utf-8', newline='\n')
    seg_acct = quota.Account('or-seg', 'openrouter', auth_ref=f'segredos:{seg}#OPENROUTER_SEG')
    seg_buckets = quota_openrouter.fetch_openrouter(seg_acct, 2.0, http_get=multi_http, env={}, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    assert any(b.metric == 'credits' and b.value == 9.0 for b in seg_buckets)


def test_ollama_honest_usage_only_and_unavailable(tmp_path):
    tok = 'dummy-ollama-val-999'
    auth_file = tmp_path / 'auth.json'
    auth_file.write_text(json.dumps({'ollama-cloud': {'key': tok}}), encoding='utf-8', newline='\n')
    payload = {'range': '7d', 'totals': {'request_count': 42, 'usage_usd': 1.25, 'input_tokens': 1000, 'cached_input_tokens': 0, 'output_tokens': 500}}

    buckets = quota_ollama.fetch_ollama(OL_ACCT, 2.0, http_get=lambda _u, _h, _t: payload, env={}, opencode_auth_path=auth_file, now=NOW)
    assert len(buckets) == 1
    b = buckets[0]
    assert b.kind == 'usage_only' and b.kind not in ('remaining_pct', 'remaining_requests')
    assert (b.group, b.metric, b.value) == ('API', 'usage_7d', 1.25)
    assert '42 reqs' in (b.detail or '') and tok not in repr(b)

    def boom(_u, _h, _t):
        raise RuntimeError(f'failed with {tok}')

    err = quota_ollama.fetch_ollama(OL_ACCT, 2.0, http_get=boom, env={'OLLAMA_API_KEY': tok}, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    assert len(err) == 1 and err[0].kind == 'unknown' and err[0].detail == 'ollama-cloud unavailable'
    assert tok not in repr(err)

    missing = quota_ollama.fetch_ollama(OL_ACCT, 2.0, env={}, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    assert len(missing) == 1 and missing[0].kind == 'unknown'


def test_opencode_stats_and_unobservable_inventory(tmp_path):
    secret_ali, secret_nv, secret_gem = 'ali-secret-111', 'nv-secret-222', 'AIza-gem-333'
    auth_file = tmp_path / 'auth.json'
    auth_file.write_text(json.dumps({
        'openrouter': {'key': 'or-ignored'},
        'ollama-cloud': {'key': 'ol-ignored'},
        'alibaba-coding-plan': {'key': secret_ali},
        'nvidia': {'key': secret_nv},
    }), encoding='utf-8', newline='\n')
    stats_payload = {'sessions': 12, 'cost': 0.0, 'tokens': {'input': 3_000_000, 'output': 200_000, 'reasoning': 70_000, 'cache': {'read': 900_000, 'write': 100_000}}}

    def runner(argv, timeout):
        assert argv == ['opencode', 'stats', '--days', '7', '--models', '--cost', '--json']
        assert timeout == 2.0
        return 0, json.dumps(stats_payload), ''

    buckets = quota_opencode.fetch_opencode(OC_ACCT, 2.0, runner=runner, env={'GEMINI_API_KEY': secret_gem}, opencode_auth_path=auth_file, now=NOW)
    by_gm = {(b.group, b.metric): b for b in buckets}
    assert by_gm[('local (7d)', 'usage_7d')].kind == 'usage_only'
    assert by_gm[('local (7d)', 'usage_7d')].value == 12.0
    assert by_gm[('local (7d)', 'usage_7d')].detail == '12 sessões · 4.27M tok'
    inv = by_gm[('configurados', 'unobservable')]
    assert inv.kind == 'unknown' and inv.detail == 'alibaba-coding-plan, gemini-api, nvidia (teto não observável)'
    for secret in (secret_ali, secret_nv, secret_gem):
        assert secret not in repr(buckets)

    def missing_bin(_argv, _timeout):
        raise FileNotFoundError('opencode not found')

    down = quota_opencode.fetch_opencode(OC_ACCT, 2.0, runner=missing_bin, env={}, opencode_auth_path=tmp_path / 'none.json', now=NOW)
    assert len(down) == 1 and down[0].kind == 'unknown' and down[0].detail == 'opencode unavailable'

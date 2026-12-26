# quota_ollama.py — Ollama Cloud honest usage_only quota adapter.
from math import isfinite
from pathlib import Path

from quota_http import http_get_json, read_opencode_key, resolve_runtime, resolve_single_ref
from quota_model import Account, Bucket

_USAGE_URL = 'https://ollama.com/api/usage'


def _resolve_key(auth_ref: str, env: dict[str, str], auth_path: Path) -> str | None:
    if auth_ref == 'native':
        return read_opencode_key(auth_path, 'ollama-cloud') or (env.get('OLLAMA_API_KEY') or '').strip() or None
    resolved = resolve_single_ref(auth_ref, env, auth_path)
    return resolved[1] if resolved else None


def fetch_ollama(account: Account, timeout: float, *, http_get=None, env=None, opencode_auth_path=None, now=None) -> list[Bucket]:
    stamp, env_map, auth_path = resolve_runtime(env, opencode_auth_path, now)
    secret_key = _resolve_key(account.auth_ref, env_map, auth_path)
    if not secret_key:
        return [Bucket(account.id, account.provider, 'API', 'status', 'unknown', None, stamp, detail='ollama-cloud unavailable')]

    getter = http_get or http_get_json
    try:
        payload = getter(_USAGE_URL, {'Authorization': f'Bearer {secret_key}'}, timeout)
        totals = payload['totals'] if isinstance(payload, dict) and isinstance(payload.get('totals'), dict) else None
        if totals is None:
            raise ValueError('missing totals')
        rng = str(payload.get('range') or '7d')
        req_count = int(totals['request_count'])
        usage_usd = float(totals['usage_usd'])
        if not isfinite(usage_usd):
            raise ValueError('invalid usage_usd')
        return [Bucket(
            account.id, account.provider, 'API', f'usage_{rng}', 'usage_only',
            round(usage_usd, 4), stamp, detail=f'{req_count} reqs · US$ {usage_usd:.2f} ({rng})',
        )]
    except Exception:
        return [Bucket(account.id, account.provider, 'API', 'status', 'unknown', None, stamp, detail='ollama-cloud unavailable')]

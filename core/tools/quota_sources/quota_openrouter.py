# quota_openrouter.py — OpenRouter multi-key quota adapter with creator_user_id deduplication.
from pathlib import Path

from quota_http import finite_float as _num, http_get_json, read_opencode_key, resolve_runtime, resolve_single_ref
from quota_model import Account, Bucket

_AUTH_URL = 'https://openrouter.ai/api/v1/auth/key'
_CREDITS_URL = 'https://openrouter.ai/api/v1/credits'


def _resolve_keys(auth_ref: str, env: dict[str, str], auth_path: Path) -> list[tuple[str, str]]:
    if auth_ref == 'native':
        found: list[tuple[str, str]] = []
        oc_key = read_opencode_key(auth_path, 'openrouter')
        if oc_key:
            found.append(('opencode', oc_key))
        for name in sorted(k for k in env if k.startswith('OPENROUTER_') and env[k].strip()):
            found.append((name, env[name].strip()))
        return found
    resolved = resolve_single_ref(auth_ref, env, auth_path)
    return [resolved] if resolved else []


def _extract_data(payload: object) -> dict | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get('data') if 'data' in payload else payload
    return data if isinstance(data, dict) else None


def _safe_get(http_get, url: str, key: str, timeout: float) -> dict | None:
    try:
        return _extract_data(http_get(url, {'Authorization': f'Bearer {key}'}, timeout))
    except Exception:
        return None


def fetch_openrouter(account: Account, timeout: float, *, http_get=None, env=None, opencode_auth_path=None, now=None) -> list[Bucket]:
    stamp, env_map, auth_path = resolve_runtime(env, opencode_auth_path, now)
    keys = _resolve_keys(account.auth_ref, env_map, auth_path)
    if not keys:
        return [Bucket(account.id, account.provider, 'conta', 'status', 'unknown', None, stamp, detail='no openrouter key')]

    getter = http_get or http_get_json
    results: list[tuple[str, dict | None, dict | None]] = []
    for label, secret_key in keys:
        auth_data = _safe_get(getter, _AUTH_URL, secret_key, timeout)
        credits_data = _safe_get(getter, _CREDITS_URL, secret_key, timeout)
        results.append((label, auth_data, credits_data))

    groups: dict[tuple, list[tuple[dict, dict | None]]] = {}
    for idx, (_label, auth_data, credits_data) in enumerate(results):
        if auth_data is None:
            continue
        uid = auth_data.get('creator_user_id')
        gkey = ('uid', str(uid)) if uid not in (None, '') else ('anon', idx)
        groups.setdefault(gkey, []).append((auth_data, credits_data))

    buckets: list[Bucket] = []
    n_groups = len(groups)
    for idx, entries in enumerate(groups.values(), 1):
        n = len(entries)
        group = 'conta' if n_groups == 1 and n == 1 else (f'conta ({n} chaves)' if n_groups == 1 else f'conta #{idx} ({n} chaves)')
        prefix = '' if n_groups == 1 else f'acct{idx}:'
        cred = next((c for _a, c in entries if c is not None), None)
        if cred is not None:
            tot_c, tot_u = _num(cred.get('total_credits')), _num(cred.get('total_usage'))
            if tot_c is not None and tot_u is not None:
                buckets.append(Bucket(
                    account.id, account.provider, group, f'{prefix}credits', 'balance_usd',
                    round(max(0.0, tot_c - tot_u), 4), stamp, limit=round(tot_c, 4), detail='live',
                ))
        free_daily = next(
            (a.get('free_model_daily_requests') for a, _c in entries if isinstance(a.get('free_model_daily_requests'), dict)),
            None,
        )
        if free_daily is not None:
            rem, lim = _num(free_daily.get('remaining')), _num(free_daily.get('limit'))
            if rem is not None and lim is not None:
                buckets.append(Bucket(
                    account.id, account.provider, group, f'{prefix}free_daily', 'remaining_requests',
                    rem, stamp, limit=lim, detail='live',
                ))

    for label, auth_data, _credits_data in results:
        kgroup = f'chave:{label}'
        if auth_data is None:
            buckets.append(Bucket(account.id, account.provider, kgroup, f'{label}:status', 'unknown', None, stamp, detail='auth/key unavailable'))
            continue
        lim_rem, lim = _num(auth_data.get('limit_remaining')), _num(auth_data.get('limit'))
        if lim_rem is not None:
            buckets.append(Bucket(
                account.id, account.provider, kgroup, f'{label}:key_limit', 'balance_usd',
                round(lim_rem, 4), stamp, limit=round(lim, 4) if lim is not None else None, detail='live',
            ))
        else:
            usage = _num(auth_data.get('usage')) or 0.0
            buckets.append(Bucket(
                account.id, account.provider, kgroup, f'{label}:key_usage', 'usage_only',
                round(usage, 4), stamp, detail=f'US$ {usage:.2f} gasto total',
            ))
    return buckets

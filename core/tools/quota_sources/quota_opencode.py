# quota_opencode.py — OpenCode local stats and unobservable configured providers inventory.
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from quota_agy import run_subprocess
from quota_model import Account, Bucket, utc_stamp

_STATS_CMD = ['opencode', 'stats', '--days', '7', '--models', '--cost', '--json']
_OBSERVED_PROVIDERS = {'openrouter', 'ollama-cloud', 'ollama', 'opencode'}


def _format_tokens(total: int) -> str:
    if total >= 1_000_000:
        return f'{total / 1_000_000:.2f}M tok'
    if total >= 1_000:
        return f'{total / 1_000:.0f}k tok'
    return f'{total} tok'


def _unobservable_providers(auth_path: Path, env: dict[str, str]) -> list[str]:
    names: set[str] = set()
    try:
        data = json.loads(auth_path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            names.update(k for k in data if isinstance(k, str) and k not in _OBSERVED_PROVIDERS)
    except (OSError, json.JSONDecodeError):
        pass
    if (env.get('GEMINI_API_KEY') or '').strip():
        names.add('gemini-api')
    return sorted(names)


def fetch_opencode(
    account: Account,
    timeout: float,
    *,
    runner=None,
    env=None,
    opencode_auth_path=None,
    now=None,
) -> list[Bucket]:
    stamp = utc_stamp(now or datetime.now(timezone.utc))
    env_map = dict(os.environ) if env is None else dict(env)
    auth_path = Path(opencode_auth_path) if opencode_auth_path is not None else Path.home() / '.local/share/opencode/auth.json'
    run = runner or run_subprocess

    buckets: list[Bucket] = []
    try:
        sub_timeout = max(0.2, timeout - 0.3) if runner is None else timeout
        code, out, _ = run(_STATS_CMD, sub_timeout)
        if code:
            raise ValueError('opencode stats non-zero exit')
        payload = json.loads(out)
        if not isinstance(payload, dict) or 'sessions' not in payload:
            raise ValueError('invalid stats payload')
        sessions = int(payload['sessions'])
        tokens = payload.get('tokens') if isinstance(payload.get('tokens'), dict) else {}
        cache = tokens.get('cache') if isinstance(tokens.get('cache'), dict) else {}
        total_tok = sum(
            int(v or 0)
            for v in (tokens.get('input'), tokens.get('output'), tokens.get('reasoning'), cache.get('read'), cache.get('write'))
        )
        buckets.append(Bucket(
            account.id, account.provider, 'local (7d)', 'usage_7d', 'usage_only',
            float(sessions), stamp, detail=f'{sessions} sessões · {_format_tokens(total_tok)}',
        ))
    except Exception:
        buckets.append(Bucket(account.id, account.provider, 'local (7d)', 'status', 'unknown', None, stamp, detail='opencode unavailable'))

    unobservable = _unobservable_providers(auth_path, env_map)
    if unobservable:
        buckets.append(Bucket(
            account.id, account.provider, 'configurados', 'unobservable', 'unknown',
            None, stamp, detail=f"{', '.join(unobservable)} (teto não observável)",
        ))
    return buckets

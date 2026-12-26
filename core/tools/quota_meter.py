# quota_meter.py — universal quota snapshots and atomic local cache (stdlib-only facade).
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import suppress
from dataclasses import asdict
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Callable

_SOURCES = str(Path(__file__).resolve().with_name('quota_sources'))
if _SOURCES not in sys.path:
    sys.path.insert(0, _SOURCES)

from quota_agy import fetch_agy, run_subprocess  # noqa: E402
from quota_cache import _read_cache, merge_cache_state, update_cache  # noqa: E402
from quota_codex import fetch_codex  # noqa: E402
from quota_model import (  # noqa: E402
    AUTH_REF, SECRET, UTC_SECONDS, VALID_KINDS, Account, Bucket,
    as_utc, bucket_status, parse_utc, sanitize_detail, utc_stamp,
)
from quota_ollama import fetch_ollama  # noqa: E402
from quota_opencode import fetch_opencode  # noqa: E402
from quota_openrouter import fetch_openrouter  # noqa: E402
from quota_render import _duration, render_human  # noqa: E402

PROVIDERS: dict[str, Callable[[Account, float], list[Bucket]]] = {
    'agy': fetch_agy,
    'codex': fetch_codex,
    'openrouter': fetch_openrouter,
    'ollama-cloud': fetch_ollama,
    'opencode': fetch_opencode,
}


def load_accounts(config_path: Path | None = None) -> list[Account]:
    path = config_path or Path(os.environ.get('WOS_QUOTA_CONFIG') or Path.home() / '.config/wos/quota-accounts.json')
    defaults = [
        Account('agy', 'agy', label='Antigravity'),
        Account('codex', 'codex', label='Codex'),
        Account('openrouter', 'openrouter', label='OpenRouter'),
        Account('ollama-cloud', 'ollama-cloud', label='Ollama Cloud'),
        Account('opencode', 'opencode', label='OpenCode'),
    ]
    try:
        configured = [Account(**row) for row in json.loads(path.read_text(encoding='utf-8'))['accounts']]
    except FileNotFoundError:
        return defaults
    by_id = {a.id: a for a in configured}
    if len(by_id) != len(configured):
        raise ValueError('IDs duplicados no registro de contas')
    return list(by_id.values())


def collect(accounts, *, cache_path, timeout=5.0, cache_only=False, providers=None, now=None) -> dict:
    accounts, live, failures = list(accounts), [], {}
    if len({a.id for a in accounts}) != len(accounts):
        raise ValueError('IDs de conta duplicados')
    if cache_only:
        existing, warning = _read_cache(cache_path)
        state, cache_state = merge_cache_state(existing, []), 'cache'
    else:
        providers = PROVIDERS if providers is None else providers
        executor = ThreadPoolExecutor(max_workers=max(1, len(accounts)))
        try:
            futures = {a.id: executor.submit(providers[a.provider], a, timeout) for a in accounts if a.provider in providers}
            done = wait(futures.values(), timeout=timeout).done
            for a in accounts:
                try:
                    future = futures.get(a.id)
                    if future not in done:
                        raise TimeoutError('Tempo de coleta excedido' if future else 'Provedor sem adaptador')
                    buckets = [b for b in future.result() if (b.account_id, b.provider) == (a.id, a.provider)]
                    if not buckets:
                        raise ValueError('Sonda sem amostras')
                    live.extend(buckets)
                except Exception as exc:
                    failures[a.id] = sanitize_detail(str(exc)) or 'Falha na coleta'
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        state, saved, warning = update_cache(cache_path, live)
        cache_state = ('live' if live else 'offline') if saved else 'read_only'
    now_utc = as_utc(now) if now else datetime.now(timezone.utc)
    stamp, rows, cached = utc_stamp(now_utc), [], sorted(state['buckets'].items())
    for a in accounts:
        matches = [b for _, b in cached if (b['account_id'], b['provider']) == (a.id, a.provider)]
        for row in matches or [asdict(Bucket(a.id, a.provider, 'Conta', 'quota', 'unknown', None, stamp, detail=failures.get(a.id)))]:
            age = max(0, int((now_utc - parse_utc(row['observed_at'])).total_seconds()))
            rows.append(dict(row, age_s=age, status=bucket_status(Bucket(**row), now_utc)))
    warnings = [f'[{a}] {detail}' for a, detail in failures.items()] + ([warning] if warning else [])
    return dict(schema_version=1, generated_at=stamp, cache_state=cache_state, warnings=warnings,
                accounts=[dict(id=a.id, provider=a.provider, auth_ref=a.auth_ref, label=a.label) for a in accounts], buckets=rows)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='quota')
    for flag in ('--json', '--cache-only'):
        parser.add_argument(flag, action='store_true')
    parser.add_argument('--account', action='append')
    parser.add_argument('--timeout', type=float, default=5.0)
    for flag in ('--config', '--cache'):
        parser.add_argument(flag, type=Path)
    args = parser.parse_args(argv)
    if not isfinite(args.timeout) or args.timeout <= 0:
        parser.error('--timeout deve ser positivo e finito')
    try:
        accounts = load_accounts(args.config)
    except (OSError, ValueError, TypeError, KeyError):
        parser.error('Registro de contas inválido ou ilegível')
    accounts = [a for a in accounts if not args.account or a.id in args.account]
    path = args.cache or Path(os.environ.get('WOS_QUOTA_CACHE') or Path.home() / '.cache/wos/quota.json')
    snapshot = collect(accounts, cache_path=path, timeout=args.timeout, cache_only=args.cache_only)
    print(json.dumps(snapshot, ensure_ascii=False, indent=2) if args.json else render_human(snapshot))
    return 0


__all__ = [
    'AUTH_REF', 'PROVIDERS', 'SECRET', 'UTC_SECONDS', 'VALID_KINDS', 'Account', 'Bucket',
    '_duration', '_read_cache', 'as_utc', 'bucket_status', 'collect', 'load_accounts', 'main',
    'merge_cache_state', 'os', 'parse_utc', 'fetch_agy', 'fetch_codex', 'fetch_ollama', 'fetch_opencode',
    'fetch_openrouter', 'render_human', 'run_subprocess', 'sanitize_detail', 'subprocess', 'update_cache', 'utc_stamp',
]

# quota_cache.py — atomic local cache outside the repo with flock locking and observed_at merge.
import fcntl
import json
import os
import tempfile
import time
from contextlib import suppress
from dataclasses import asdict
from itertools import chain
from pathlib import Path

from quota_model import SECRET, Bucket, parse_utc, sanitize_detail


def _read_cache(path: Path, *, strict: bool = False) -> tuple[dict, str | None]:
    try:
        state = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}, None
    except OSError as exc:
        if strict:
            raise
        return {}, sanitize_detail(f'Cache indisponível ({exc.strerror or exc})')
    except ValueError:
        return {}, 'Cache corrompido (JSON inválido)'
    if not isinstance(state, dict) or state.get('schema_version') != 1:
        return {}, 'Cache com versão incompatível'
    return {k: state[k] for k in ('buckets', 'cleared_at') if isinstance(state.get(k), dict)}, None


def merge_cache_state(existing: dict, new_buckets: list[Bucket], cleared_at: dict[str, str] | None = None) -> dict:
    rows, clears, cached = {}, {}, []
    src = existing if isinstance(existing, dict) else {}
    raw_buckets = src.get('buckets') if isinstance(src.get('buckets'), dict) else {}
    for raw in raw_buckets.values():
        with suppress(TypeError, ValueError, OverflowError):
            cached.append(Bucket(**raw))
    for b in chain(cached, new_buckets):
        key = f'{b.account_id}::{b.metric}'
        if b.observed_at > rows.get(key, {}).get('observed_at', ''):
            rows[key] = asdict(b)
    prev_clears = src.get('cleared_at') if isinstance(src.get('cleared_at'), dict) else {}
    for account_id, stamp in chain(prev_clears.items(), (cleared_at or {}).items()):
        with suppress(TypeError, ValueError, OverflowError):
            dt = parse_utc(stamp)
            if dt.tzinfo and not SECRET.search(account_id) and (account_id not in clears or dt > parse_utc(clears[account_id])):
                clears[account_id] = stamp
    return {'schema_version': 1, 'buckets': rows, 'cleared_at': clears}


def update_cache(cache_path: Path, new_buckets: list[Bucket], cleared_at: dict[str, str] | None = None,
                 lock_timeout: float = 1.0) -> tuple[dict, bool, str | None]:
    try:
        cache_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with Path(f'{cache_path}.lock').open('ab') as lock:
            deadline = time.monotonic() + lock_timeout
            while True:
                with suppress(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                if (remaining := deadline - time.monotonic()) <= 0:
                    raise TimeoutError('Espera pelo lock excedida')
                time.sleep(min(remaining, 0.02))
            existing, read_warn = _read_cache(cache_path, strict=True)
            state = merge_cache_state(existing, new_buckets, cleared_at)
            with tempfile.NamedTemporaryFile('w', dir=cache_path.parent, delete=False, encoding='utf-8', newline='\n') as temp:
                try:
                    json.dump(state, temp, ensure_ascii=False, allow_nan=False)
                    temp.flush()
                    os.fsync(temp.fileno())
                    os.replace(temp.name, cache_path)
                finally:
                    Path(temp.name).unlink(missing_ok=True)
        return state, True, read_warn
    except OSError as exc:
        existing, _ = _read_cache(cache_path)
        return merge_cache_state(existing, new_buckets, cleared_at), False, sanitize_detail(
            f'Cache indisponível ({exc.strerror or exc})')

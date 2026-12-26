# quota_codex.py — Codex live app-server JSON-RPC adapter and honest JSONL fallback.
import json
import os
import select
import signal
import subprocess
import time
from contextlib import suppress
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path

from quota_model import Account, Bucket, as_utc, parse_utc, utc_stamp

_CODEX_CMD = ['codex', 'app-server']
_LIVE_KEYS = ('planType', 'usedPercent', 'windowDurationMins', 'resetsAt', 'hasCredits')
_JSONL_KEYS = ('plan_type', 'used_percent', 'window_minutes', 'resets_at', 'has_credits')


def _num(val) -> float | None:
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and isfinite(val) else None


def _read_rpc(proc, fd: int, buf: bytearray, target_id: int, deadline: float) -> dict | None:
    while True:
        while b'\n' in buf:
            raw, _, rest = buf.partition(b'\n')
            buf[:] = rest
            line = raw.decode('utf-8', errors='replace').strip()
            if not line:
                continue
            with suppress(json.JSONDecodeError):
                msg = json.loads(line)
                if isinstance(msg, dict) and msg.get('id') == target_id:
                    return msg
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise TimeoutError('Tempo de coleta excedido')
        chunk = os.read(fd, 4096)
        if not chunk:
            return None
        buf.extend(chunk)


def _run_app_server(timeout: float) -> dict | None:
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        _CODEX_CMD, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8', bufsize=1, start_new_session=True,
    ) as proc:
        try:
            buf = bytearray()
            fd = proc.stdout.fileno()
            init = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                    'params': {'clientInfo': {'name': 'wos-quota', 'version': '0.1'}}}
            proc.stdin.write(json.dumps(init) + '\n')
            proc.stdin.flush()
            if not _read_rpc(proc, fd, buf, 1, deadline):
                return None
            proc.stdin.write(json.dumps({'jsonrpc': '2.0', 'method': 'initialized', 'params': {}}) + '\n')
            proc.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'account/rateLimits/read', 'params': {}}) + '\n')
            proc.stdin.flush()
            resp = _read_rpc(proc, fd, buf, 2, deadline)
            return resp.get('result') if isinstance(resp, dict) and isinstance(resp.get('result'), dict) else None
        finally:
            with suppress(ProcessLookupError, OSError):
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            with suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=1)


def _window_metric(mins_raw, default: str) -> str:
    mins = _num(mins_raw)
    if mins is None or mins <= 0:
        return default
    m = int(mins)
    return '5h' if m == 300 else 'weekly' if m == 10080 else (f'{m // 60}h' if m % 60 == 0 else f'{m}m')


def _parse_entry(account: Account, limit_id: str, entry: dict, observed_at: str, detail: str, *, camel: bool) -> list[Bucket]:
    k_plan, k_used, k_mins, k_reset, k_has = _LIVE_KEYS if camel else _JSONL_KEYS
    plan = entry.get(k_plan)
    group = f'{plan} ({limit_id})' if plan else str(limit_id)
    out = []
    for win_name, default_metric in (('primary', '5h'), ('secondary', 'weekly')):
        win = entry.get(win_name)
        if not isinstance(win, dict):
            continue
        used = _num(win.get(k_used))
        if used is None:
            continue
        val = round(max(0.0, min(100.0, 100.0 - used)), 2)
        ep = _num(win.get(k_reset))
        reset_at = utc_stamp(datetime.fromtimestamp(ep, tz=timezone.utc)) if ep is not None else None
        out.append(Bucket(account.id, account.provider, group, _window_metric(win.get(k_mins), default_metric),
                          'remaining_pct', val, observed_at, reset_at, detail=detail))
    credits = entry.get('credits')
    if isinstance(credits, dict):
        if credits.get('unlimited') is True:
            out.append(Bucket(account.id, account.provider, group, 'credits', 'usage_only', 0.0,
                              observed_at, detail='unlimited' if camel else detail))
        else:
            bal = _num(credits.get('balance'))
            if credits.get(k_has) is True or (bal is not None and bal > 0):
                out.append(Bucket(account.id, account.provider, group, 'credits', 'balance_usd',
                                  bal if bal is not None else 0.0, observed_at, detail=detail))
    return out


def _parse_live(account: Account, result: dict | None, observed_at: str) -> list[Bucket]:
    if not isinstance(result, dict):
        return []
    by_id = result.get('rateLimitsByLimitId')
    if not isinstance(by_id, dict) or not by_id:
        rl = result.get('rateLimits')
        by_id = {rl.get('limitId') or 'codex': rl} if isinstance(rl, dict) else {}
    buckets = []
    for limit_id, entry in by_id.items():
        if isinstance(entry, dict):
            buckets.extend(_parse_entry(account, str(limit_id), entry, observed_at, 'live', camel=True))
    return buckets


def _from_jsonl(account: Account, sessions_dir: Path | str | None) -> list[Bucket]:
    root = Path(sessions_dir) if sessions_dir is not None else Path(
        os.environ.get('CODEX_SESSIONS_DIR') or Path.home() / '.codex' / 'sessions')
    if not root.is_dir():
        return []
    files = []
    for path in root.rglob('*.jsonl'):
        with suppress(OSError):
            files.append((path.stat().st_mtime, path))
    files.sort(key=lambda item: item[0], reverse=True)
    latest: dict[str, tuple[datetime, dict]] = {}
    for _, path in files[:25]:
        with suppress(OSError), path.open('r', encoding='utf-8', errors='replace') as fh:
            for line in fh:
                with suppress(json.JSONDecodeError, ValueError, TypeError):
                    obj = json.loads(line)
                    if not isinstance(obj, dict) or not isinstance(obj.get('timestamp'), str):
                        continue
                    dt = as_utc(parse_utc(obj['timestamp']))
                    payload = obj.get('payload')
                    rl = payload.get('rate_limits') if isinstance(payload, dict) else obj.get('rate_limits')
                    if not isinstance(rl, dict):
                        continue
                    lid = str(rl.get('limit_id') or 'codex')
                    if lid not in latest or dt > latest[lid][0]:
                        latest[lid] = (dt, rl)
    buckets = []
    for lid, (dt, rl) in latest.items():
        buckets.extend(_parse_entry(account, lid, rl, utc_stamp(dt), 'jsonl-fallback', camel=False))
    return buckets


def fetch_codex(account: Account, timeout: float, *, runner=None, sessions_dir=None, now=None) -> list[Bucket]:
    now_utc = as_utc(now) if now else datetime.now(timezone.utc)
    stamp = utc_stamp(now_utc)
    result = None
    with suppress(OSError, TimeoutError, ValueError, subprocess.SubprocessError):
        result = runner(timeout) if runner is not None else _run_app_server(timeout)
    buckets = _parse_live(account, result, stamp)
    if buckets:
        return buckets
    buckets = _from_jsonl(account, sessions_dir)
    if buckets:
        return buckets
    return [Bucket(account.id, account.provider, 'codex', 'status', 'unknown', None, stamp, detail='codex unavailable')]

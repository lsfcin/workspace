# quota_agy.py — subprocess runner with process-group kill and Antigravity (agy) quota adapter.
import json
import os
import re
import signal
import subprocess
from contextlib import suppress
from datetime import datetime, timezone

from quota_model import Account, Bucket, sanitize_detail, utc_stamp


def run_subprocess(argv: list[str], timeout: float) -> tuple[int, str, str]:
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8',
                          errors='replace', start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise TimeoutError('Tempo de coleta excedido') from None
        return proc.returncode, out, err


def fetch_agy(account: Account, timeout: float, runner=None) -> list[Bucket]:
    code, out, _ = (runner or run_subprocess)(['agy', 'usage', '--json'], timeout)
    if code:
        raise ValueError(f'agy usage terminou com código {code}')
    payload = json.loads(out)
    if payload.get('status', 'SUCCESS') != 'SUCCESS':
        raise ValueError('agy usage retornou erro')
    data = (payload.get('command') or {}).get('data') or {}
    if 'groups' in data:
        rows = ((g['name'], b['window'], float(b['remaining_fraction']) * 100, b.get('reset_time'))
                for g in data['groups'] for b in g['buckets'])
    else:
        tsv = re.findall(r'^([^\t\n]+)\t([^\t\n]+)\t *(\d+(?:\.\d+)?)% *\t([^\t\n]*)$', payload.get('response', ''), re.M)
        rows = ((g.strip(), w.strip(), float(pct), reset.strip()) for g, w, pct, reset in tsv)
    stamp = utc_stamp(datetime.now(timezone.utc))
    group_keys = {'gemini models': 'gemini', 'claude and gpt models': '3p'}
    windows = {'5-hour': '5h', 'five-hour': '5h', '7d': 'weekly', '7-day': 'weekly', 'week': 'weekly'}
    result = []
    for group, window, percent, reset in rows:
        group, window = sanitize_detail(group), sanitize_detail(window)
        key = group_keys.get(group.casefold()) or re.sub(r'[^a-z0-9]+', '-', group.casefold()).strip('-')
        window = re.sub(r'[^a-z0-9]+', '-', window.casefold()).strip('-').removesuffix('-window')
        if 0 <= percent <= 100 and key and window:
            result.append(Bucket(account.id, account.provider, group, f'{key}:{windows.get(window, window)}',
                                 'remaining_pct', round(percent, 1), stamp, reset if reset and reset != '-' else None, 100))
    return result

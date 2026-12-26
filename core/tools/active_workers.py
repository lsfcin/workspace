"""Admission records for workers, with one shared lock for pooled and unpooled calls."""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'core' / 'hooks'))
from platform_law import locked  # noqa: E402

SLOTS = ROOT / 'core' / 'state' / 'worker_slots'
ACTIVE = ROOT / 'core' / 'state' / 'active_workers'
MAX_ACTIVE = 2


def admission_lock(slots: Path):
    return locked(slots.parent / 'worker_slots.flock')


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def process_start_time(pid: int) -> int | None:
    """Start time in clock ticks of a live process, or None when it has exited."""
    try:
        # The name in parentheses can itself contain spaces, newlines and closing parentheses.
        fields = Path(f'/proc/{pid}/stat').read_bytes().rsplit(b')', 1)[1].split()
    except OSError:
        if _alive(pid):
            raise
        return None
    return None if fields[0] in (b'Z', b'X') else int(fields[19])


def _reap(directory: Path) -> list[dict]:
    """Read pool records with the admission lock held."""
    live = []
    for path in directory.glob('*.json'):
        try:
            row = json.loads(path.read_text(encoding='utf-8'))
            pid, start_time = row['pid'], row['start_time']
            if type(pid) is not int or pid < 1 or type(start_time) is not int or not isinstance(row['pool'], str):
                raise ValueError('invalid worker record')
        except (FileNotFoundError, ValueError, TypeError, KeyError):
            path.unlink(missing_ok=True)
            continue
        try:
            current = process_start_time(pid)
        except OSError:
            # If /proc is unavailable for a live PID, keep its pool reserved until it can be checked.
            current = start_time
        if current == start_time:
            live.append(row)
        else:
            path.unlink(missing_ok=True)
    return live


def read(directory: Path, slots: Path) -> list[dict]:
    if not directory.is_dir():
        return []
    with admission_lock(slots):
        return _reap(directory)


def admit(directory: Path, slots: Path, *, pool: str, worker: str, max_live: int,
          floor_mb: int, reserve_mb: int, memory: Callable[[], int | None]) -> tuple[Path | None, str]:
    """(slot, refusal) under the admission lock. Pooled calls use their record as the slot."""
    active = _reap(directory)
    if pool:
        in_pool = [r for r in active if r['pool'] == pool]
        if len(in_pool) >= MAX_ACTIVE:
            who = ', '.join(r.get('worker', '?') for r in in_pool)
            return None, f'worker {worker} refused: pool {pool} is busy ({who})'
    slots.mkdir(parents=True, exist_ok=True)
    live = len(active)
    for slot in slots.iterdir():
        if _alive(int(slot.name.split('-', 1)[0])):
            live += 1
        else:
            slot.unlink(missing_ok=True)
    need = floor_mb + reserve_mb * live
    if live >= max_live:
        return None, f'worker refused: {live} live workers, the cap is {max_live}; retry when one ends'
    if (free := memory()) is not None and free < need:
        return None, (f'worker refused: {free} MB available, {need} MB needed '
                      f'({floor_mb} floor + {reserve_mb} for each of {live} live); free memory, then retry')
    name = f'{os.getpid()}-{os.urandom(4).hex()}'
    if pool:
        directory.mkdir(parents=True, exist_ok=True)
        return directory / f'{name}.json', ''
    slot = slots / name
    slot.touch()
    return slot, ''


def write_record(path: Path, *, pid: int, pool: str, worker: str, harness: str, vendor: str) -> bool:
    """With the lock held, record a live guard. Return False if its identity cannot be verified."""
    try:
        start_time = process_start_time(pid)
    except OSError:
        return False
    if start_time is not None:
        row = dict(worker=worker, pool=pool, harness=harness, vendor=vendor, pid=pid, start_time=start_time)
        path.write_text(json.dumps(row), encoding='utf-8', newline='\n')
    return True

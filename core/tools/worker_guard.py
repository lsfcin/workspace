# worker_guard.py — kill worker process tree when caller dies or deadline passes.
#
# b20261124-worker-outlives-caller: 39 `opencode run` outlived their callers, some for 14 h.
# A timeout that lives in the caller dies with it; this one lives beside the worker.
#
# The caller holds the write end of a pipe. EOF tells the guard the caller died, including after
# SIGKILL or OOM. Unlike PDEATHSIG, this survives a fork and tracks the process instead of a thread.
#
# A user systemd scope bounds the whole tree, including descendants that call setsid. Without a
# scope the guard uses a process group, which setsid can escape.
from __future__ import annotations

import os
import select
import signal
import subprocess
import sys
import time
from collections import Counter
from contextlib import ExitStack, suppress
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import active_workers as registry  # noqa: E402
from active_workers import ACTIVE as ACTIVE, SLOTS as SLOTS, process_start_time as process_start_time  # noqa: E402

GRACE_S = 5   # a worker past its deadline gets this long after SIGTERM to flush and go
MAX_LIVE = 4          # workers alive at once on this machine, every session counted
MEM_FLOOR_MB = 2048   # MemAvailable below this, plus RESERVE_MB per live worker, refuses the spawn
RESERVE_MB = 512
MEM_MAX_MB = 2048     # default cgroup ceiling for one worker and its descendants
MEM_CODEX_MB = 4096   # MemoryMax charges used memory, not V8's reserved address space. Allow room for browser RSS.
MEM_HARD_MAX_MB = 6144
BUSY = 75             # EX_TEMPFAIL: no worker was started, try later
BUSY_PREFIX = 'worker_guard: busy: '
OOM_KILL = 'worker_guard: kernel OOM kill in worker scope'


@cache
def _scope_expansion_options() -> tuple[str, ...]:
    # Scope expansion and its opt-out arrived together in systemd 254.
    help_text = subprocess.run(['systemd-run', '--help'], capture_output=True, check=False).stdout
    return ('--expand-environment=no',) if b'--expand-environment' in help_text else ()


def contain(lifetime_s: int, mem_mb: int) -> list:
    """argv prefix that runs a command in a cgroup of its own, capped in time and memory, or []."""
    if not hasattr(os, 'getuid') or not Path(f'/run/user/{os.getuid()}/systemd/private').exists():
        return []
    return ['systemd-run', '--user', '--scope', '--quiet', '--collect', *_scope_expansion_options(),
            f'--unit=wos-worker-{os.getpid()}-{os.urandom(3).hex()}',
            '-p', f'RuntimeMaxSec={lifetime_s}', '-p', f'MemoryMax={mem_mb}M', '-p', 'MemorySwapMax=0', '--']


def memory(field: str = 'MemAvailable') -> int | None:
    """MB of a /proc/meminfo field, or None if unavailable."""
    try:
        for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
            if line.startswith(f'{field}:'):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def mem_limit_mb(requested_mb: int | None = None, *, mem_available_fn=memory,
                 live_count: int = 1, harness: str = '') -> int:
    """Raise the default scope ceiling only when the host has enough available RAM."""
    if requested_mb is None:
        try:
            requested_mb = int(os.environ.get('WOS_WORKER_MEM_MB', MEM_CODEX_MB if harness == 'codex' else MEM_MAX_MB))
        except ValueError:
            return MEM_MAX_MB
    if requested_mb <= MEM_MAX_MB:
        return MEM_MAX_MB
    avail = mem_available_fn('MemAvailable')
    if avail is None:
        return MEM_MAX_MB
    headroom = (avail - MEM_FLOOR_MB) // max(1, live_count)
    return max(MEM_MAX_MB, min(int(requested_mb), MEM_HARD_MAX_MB, headroom))


AGENTS = ('claude', 'codex', 'opencode', 'gemini', 'agy')   # a CLI's process name, as /proc spells it


def strays(hours: float, spare: set) -> list:
    """(name, pid, days, MB) of this user's agent CLIs older than `hours`, excluding `spare`."""
    try:
        uptime = float(Path('/proc/uptime').read_text(encoding='utf-8').split()[0])
    except OSError:
        return []
    tick, page, found = os.sysconf('SC_CLK_TCK'), os.sysconf('SC_PAGE_SIZE'), []
    for stat in Path('/proc').glob('[0-9]*/stat'):
        try:
            text, pid = stat.read_text(encoding='utf-8'), int(stat.parent.name)
            name, fields = text[text.index('(') + 1:text.rindex(')')], text[text.rindex(')') + 2:].split()
            age = uptime - int(fields[19]) / tick
            if (name in AGENTS and pid not in spare and age > hours * 3600
                    and stat.parent.stat().st_uid == os.getuid()):
                found.append((name, pid, age / 86400, int(fields[21]) * page // 2 ** 20))
        except (OSError, ValueError, IndexError):
            continue
    return sorted(found, key=lambda row: -row[3])


def _scope_procs() -> Path | None:
    """This process's cgroup member list, when it stands in a worker scope."""
    try:
        cgroup = Path('/proc/self/cgroup').read_text(encoding='utf-8').strip().split('::', 1)[1]
    except (OSError, IndexError):
        return None
    return Path('/sys/fs/cgroup' + cgroup) / 'cgroup.procs' if Path(cgroup).name.startswith('wos-worker-') else None


def kill_tree(pgid: int, scoped: bool = True) -> None:
    """Kill the worker's process group and any survivors in its dedicated scope."""
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    procs = _scope_procs() if scoped else None
    for _ in range(50):   # one forking while we kill shows up on the next read
        others = [int(p) for p in procs.read_text(encoding='utf-8').split() if int(p) != os.getpid()] if procs and procs.exists() else []
        if not others:
            return
        for pid in others:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.02)


def guard(fd: int, timeout: int, cmd: list, scoped: bool = True) -> int:
    """Run `cmd`; return its exit code, or 124 at the deadline, or kill everything when `fd` closes."""
    if not scoped or _scope_procs() is None:
        print('worker_guard: no cgroup here, so a process that leaves the group with setsid can outlive this call',
              file=sys.stderr)
    child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + timeout
    while True:
        if child.poll() is not None:
            # A helper can be the kernel's victim while the CLI returns an ordinary exit code.
            if child.returncode and scoped and (procs := _scope_procs()):
                with suppress(OSError):
                    events = procs.with_name('memory.events').read_text(encoding='utf-8').splitlines()
                    if any(line.startswith('oom_kill ') and line != 'oom_kill 0' for line in events):
                        print(OOM_KILL, file=sys.stderr)
            kill_tree(child.pid, scoped)   # a helper holding stdout would keep the caller waiting
            return child.returncode
        left = deadline - time.monotonic()
        if left <= 0:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(GRACE_S)
            except subprocess.TimeoutExpired:
                pass
            kill_tree(child.pid, scoped)
            child.wait()
            print(f'timed out after {timeout} s', file=sys.stderr)
            return 124
        if select.select([fd], [], [], min(left, 0.5))[0] and not os.read(fd, 1):
            kill_tree(child.pid, scoped)   # end-of-file: the caller is gone
            child.wait()
            return 137


def active_workers(directory: Path | None = None) -> list[dict]:
    return registry.read(ACTIVE if directory is None else directory, SLOTS)


def busy_pools(directory: Path | None = None) -> set[str]:
    counts = Counter(row['pool'] for row in active_workers(directory))
    return {pool for pool, count in counts.items() if count >= registry.MAX_ACTIVE}


def _admit(*, pool: str = '', worker: str = '') -> tuple[Path | None, str]:
    return registry.admit(ACTIVE, SLOTS, pool=pool, worker=worker, max_live=MAX_LIVE,
                          floor_mb=MEM_FLOOR_MB, reserve_mb=RESERVE_MB, memory=memory)


def _refuse(why: str) -> tuple[int, str, str]:
    message = BUSY_PREFIX + why
    print(message, file=sys.stderr)
    return BUSY, '', message


def _stop_guard(proc, pipe) -> None:
    pipe.close()   # EOF tells the guard to kill the worker if it is still running.
    try:
        proc.wait(timeout=GRACE_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def spawn(cmd: list, cwd: str | None = None, timeout: int = 900, *,
          worker: str = '', pool: str = '', harness: str = '', vendor: str = '',
          mem_mb: int | None = None) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of `cmd` run under the guard, or (BUSY, '', why) when admission
    refuses. The one door every worker goes through."""
    with ExitStack() as release:
        with registry.admission_lock(SLOTS):
            slot, refusal = _admit(pool=pool, worker=worker) if pool else _admit()
            if slot is None:
                return _refuse(refusal)
            release.callback(slot.unlink, missing_ok=True)
            # Admission reaped stale slots and already created this slot for an unpooled call.
            # Exclude it here and count the incoming worker once, regardless of its pool.
            live_slots = sum(path != slot for path in SLOTS.glob('*'))
            live_count = len(registry._reap(ACTIVE)) + live_slots + 1
            scope = contain(timeout + 2 * GRACE_S, mem_limit_mb(mem_mb, live_count=live_count, harness=harness))
            read, write = os.pipe()
            try:
                pipe = release.enter_context(os.fdopen(write, 'wb', buffering=0))
                argv = [*scope, sys.executable, __file__, str(read), str(timeout), '--scope' if scope else '--', *cmd]
                proc = release.enter_context(subprocess.Popen(
                    argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding='utf-8', errors='replace', pass_fds=(read,)))
            finally:
                os.close(read)
            release.callback(_stop_guard, proc, pipe)
            if pool and not registry.write_record(slot, pid=proc.pid, pool=pool, worker=worker,
                                                  harness=harness, vendor=vendor):
                return _refuse(f'worker {worker} refused: cannot verify the process start time for pool {pool}')
            # A guard never starts the worker before its admission is recorded.
            with suppress(BrokenPipeError):
                pipe.write(b'1')
        try:
            out, err = proc.communicate(timeout=timeout + 4 * GRACE_S)   # the guard's own deadline, missed
        except subprocess.TimeoutExpired as late:
            out, err = (s.decode('utf-8', 'replace') if isinstance(s, bytes) else s or ''
                        for s in (late.output, late.stderr))
            if code := proc.poll():  # an exited guard can still have descendants holding the pipes
                return code, out, err
            return 124, out, f'{err}\ntimed out after {timeout} s; the guard missed its deadline'.lstrip()
        return proc.returncode, out or '', err or ''


if __name__ == '__main__':
    fd = int(sys.argv[1])
    code = guard(fd, int(sys.argv[2]), sys.argv[4:], scoped=sys.argv[3] == '--scope') if os.read(fd, 1) else 137
    sys.exit(128 - code if code < 0 else code)

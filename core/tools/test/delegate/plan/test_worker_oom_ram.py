# Regression tests for dynamic RAM limits in worker_guard.py and OOM/SIGTERM diagnostics in workers.py.
import os
import pathlib
import signal
import subprocess
import sys
from functools import partial

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import worker_guard  # noqa: E402
import workers  # noqa: E402


@pytest.mark.parametrize(('requested', 'available', 'live_count', 'expected'), [
    (4096, 9000, 1, 4096),
    (4096, 3000, 1, 2048),
    (8192, 12000, 1, worker_guard.MEM_HARD_MAX_MB),
    (4096, 9000, 2, 3476),
    (4096, 9000, 0, 4096),
    (4096, None, 1, 2048),
])
def test_requested_ram_limit(requested, available, live_count, expected):
    def memory(field):
        assert field == 'MemAvailable'
        return available

    assert worker_guard.mem_limit_mb(requested, mem_available_fn=memory, live_count=live_count) == expected


@pytest.mark.parametrize(('value', 'expected'), [
    (None, 2048), ('4096', 4096), ('invalid', 2048), ('0', 2048), ('-4096', 2048), ('1024', 2048),
])
def test_ram_limit_from_environment(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv('WOS_WORKER_MEM_MB', raising=False)
    else:
        monkeypatch.setenv('WOS_WORKER_MEM_MB', value)
    assert worker_guard.mem_limit_mb(mem_available_fn=lambda _: 9000) == expected
    assert worker_guard.mem_limit_mb(3072, mem_available_fn=lambda _: 9000) == 3072


@pytest.mark.parametrize(('available', 'live_count', 'expected'), [
    (9000, 1, 4096), (9000, 2, 3476), (3000, 1, 2048), (None, 1, 2048),
])
def test_codex_default_uses_available_headroom(monkeypatch, available, live_count, expected):
    monkeypatch.delenv('WOS_WORKER_MEM_MB', raising=False)
    memory = lambda _: available
    assert worker_guard.mem_limit_mb(harness='codex', mem_available_fn=memory, live_count=live_count) == expected
    monkeypatch.setenv('WOS_WORKER_MEM_MB', '2048')
    assert worker_guard.mem_limit_mb(harness='codex', mem_available_fn=memory) == 2048


@pytest.mark.parametrize(('signum', 'exit_code'), [(signal.SIGKILL, 137), (signal.SIGTERM, 143), (signal.SIGUSR1, 138)])
@pytest.mark.parametrize('existing_pool', ['', 'existing'], ids=['unpooled-live', 'pooled-live'])
@pytest.mark.parametrize('incoming_pool', ['', 'incoming'], ids=['unpooled-spawn', 'pooled-spawn'])
def test_spawn_shares_headroom_and_reports_signal(
    tmp_path, monkeypatch, signum, exit_code, existing_pool, incoming_pool,
):
    monkeypatch.setattr(worker_guard, 'ACTIVE', tmp_path / 'active')
    monkeypatch.setattr(worker_guard, 'SLOTS', tmp_path / 'slots')
    monkeypatch.setattr(worker_guard, 'memory', lambda: 9000)
    with worker_guard.registry.admission_lock(worker_guard.SLOTS):
        slot, refusal = worker_guard._admit(pool=existing_pool, worker='existing')
        assert slot is not None, refusal
        if existing_pool:
            assert worker_guard.registry.write_record(
                slot, pid=os.getpid(), pool=existing_pool, worker='existing', harness='fake', vendor='fake',
            )
    monkeypatch.setattr(worker_guard, 'mem_limit_mb', partial(worker_guard.mem_limit_mb, mem_available_fn=lambda _: 9000))
    limits = []
    monkeypatch.setattr(worker_guard, 'contain', lambda _, mem_mb: limits.append(mem_mb) or [])

    cmd = [sys.executable, '-c', f'import os; os.kill(os.getpid(), {int(signum)})']
    assert worker_guard.spawn(cmd, timeout=5, pool=incoming_pool, mem_mb=4096)[0] == exit_code
    assert limits == [3476]


@pytest.mark.parametrize(('code', 'stderr', 'status', 'diagnostic'), [
    (137, 'partial output', 'signal', 'exit 137 (SIGKILL, OOM possible)'),
    (143, 'partial output', 'signal', 'exit 143 (SIGTERM)'),
    (-signal.SIGKILL, 'partial output', 'signal', 'exit -9 (SIGKILL, OOM possible)'),
    (-signal.SIGTERM, 'partial output', 'signal', 'exit -15 (SIGTERM)'),
    (-signal.SIGUSR1, 'rate limit', 'signal', 'exit -10 (SIGUSR1)'),
    (1, 'partial output', 'exit', 'exit 1'),
    (1, '', 'exit', 'exit 1'),
    (134, 'FATAL ERROR: JavaScript heap out of memory', 'oom', 'exit 134 (SIGABRT)'),
    (1, worker_guard.OOM_KILL, 'oom', 'exit 1'),
    (0, 'partial output', 'ok', ''),
])
def test_worker_failure_diagnostic(monkeypatch, tmp_path, code, stderr, status, diagnostic):
    worker = 'sol' if code else 'local'
    harness = 'codex' if code else 'ollama'
    monkeypatch.setattr(workers, 'catalog', lambda: [{'worker': worker, 'harness': harness, 'id': 'm'}])
    monkeypatch.setattr(workers, 'find', lambda _: '/bin/fake')
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    monkeypatch.setattr(worker_guard, 'spawn', lambda *args, **kw: (code, '', stderr))

    result = workers.call(worker, 'prompt')
    assert result.status == status
    if diagnostic:
        summary = f'{diagnostic}; stderr: {stderr or "(empty)"}'
        assert result.text[-160:].endswith(summary)
        assert workers.calls()[0][6].endswith(summary)
    else:
        assert result.text == stderr


def test_sol_exit_137_keeps_the_stderr_tail_and_uses_the_codex_limit(monkeypatch, tmp_path):
    monkeypatch.delenv('WOS_WORKER_MEM_MB', raising=False)
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    monkeypatch.setattr(worker_guard, 'ACTIVE', tmp_path / 'active')
    monkeypatch.setattr(worker_guard, 'SLOTS', tmp_path / 'slots')
    monkeypatch.setattr(worker_guard, 'memory', lambda: 9000)
    monkeypatch.setattr(worker_guard, 'mem_limit_mb', partial(worker_guard.mem_limit_mb, mem_available_fn=lambda _: 9000))
    limits = []
    monkeypatch.setattr(worker_guard, 'contain', lambda _, mem_mb: limits.append(mem_mb) or [])
    exe = tmp_path / 'codex'
    exe.write_text("#!/bin/sh\nprintf 'stale %0200d\\nlast stderr line\\n' 0 >&2\nexit 137\n", encoding='utf-8', newline='\n')
    exe.chmod(0o755)
    monkeypatch.setenv('CODEX', str(exe))

    result = workers.call('sol', 'prompt')
    assert result.status == 'signal' and limits == [4096]
    summary = result.text.rsplit('\n', 1)[-1]
    assert len(summary) <= 160 and summary.startswith('exit 137 (SIGKILL, OOM possible); stderr: ')
    assert summary.endswith('last stderr line') and 'stale' not in summary


@pytest.mark.parametrize('kills', [0, 1])
def test_guard_reports_kernel_oom_evidence(monkeypatch, tmp_path, capsys, kills):
    (tmp_path / 'memory.events').write_text(f'oom 1\noom_kill {kills}\noom_group_kill 0\n', encoding='utf-8', newline='\n')
    monkeypatch.setattr(worker_guard, '_scope_procs', lambda: tmp_path / 'cgroup.procs')
    read, write = os.pipe()
    try:
        assert worker_guard.guard(read, 5, [sys.executable, '-c', 'raise SystemExit(1)']) == 1
    finally:
        os.close(read)
        os.close(write)
    assert (worker_guard.OOM_KILL in capsys.readouterr().err) == bool(kills)


def test_guard_signal_survives_a_pipe_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(worker_guard, 'SLOTS', tmp_path / 'slots')
    monkeypatch.setattr(worker_guard, 'ACTIVE', tmp_path / 'active')
    monkeypatch.setattr(worker_guard, 'memory', lambda: 9000)
    monkeypatch.setattr(worker_guard, 'contain', lambda *_: [sys.executable, '-c', 'import time; time.sleep(30)'])

    def communicate(proc, *, timeout):
        proc.kill()
        proc.wait(timeout=5)
        raise subprocess.TimeoutExpired(proc.args, timeout, stderr=b'before the kill')

    monkeypatch.setattr(subprocess.Popen, 'communicate', communicate)
    assert worker_guard.spawn([sys.executable, '-c', 'pass'], timeout=1) == (-signal.SIGKILL, '', 'before the kill')

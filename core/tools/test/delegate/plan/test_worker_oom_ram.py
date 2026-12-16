# Regression tests for dynamic RAM limits in worker_guard.py and OOM/SIGTERM diagnostics in workers.py.
import os
import pathlib
import signal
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


@pytest.mark.parametrize(('signum', 'exit_code'), [(signal.SIGKILL, 137), (signal.SIGTERM, 143)])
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


@pytest.mark.parametrize(('code', 'diagnostic'), [
    (137, 'SIGKILL/OOM'), (143, 'SIGTERM/interrupted'),
    (-signal.SIGKILL, 'SIGKILL/OOM'), (-signal.SIGTERM, 'SIGTERM/interrupted'),
    (0, ''), (1, ''),
])
def test_worker_failure_diagnostic(monkeypatch, tmp_path, code, diagnostic):
    monkeypatch.setattr(workers, 'catalog', lambda: [{'worker': 'local', 'harness': 'ollama', 'id': 'm'}])
    monkeypatch.setattr(workers, 'find', lambda _: '/bin/fake')
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    monkeypatch.setattr(worker_guard, 'spawn', lambda *args, **kw: (code, '', 'partial output'))

    result = workers.call('local', 'prompt')
    assert result.status == ('unknown' if code else 'ok')
    if diagnostic:
        assert result.text.startswith(f'partial output\n{diagnostic}')
        assert 'worker_guard RAM cap is 2048 MB by default (6144 MB max)' in result.text
        assert 'Set WOS_WORKER_MEM_MB or move heavy browser/Blender checks to the orchestrator.' in result.text
        assert diagnostic in workers.calls()[0][6]
    else:
        assert result.text == 'partial output'

# Active-worker pool locks (PID, start_time), reaping, and cap=1/pool tests.
import json
import os
import select
import subprocess
import sys

import pytest

import workers

guard = workers.worker_guard

CALLER = '''
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import json, worker_guard

root = pathlib.Path(sys.argv[2])
worker_guard.ACTIVE, worker_guard.SLOTS = root / 'active', root / 'slots'
worker_guard.memory = lambda: None
worker_guard.contain = lambda *args: []
sys.stdin.read(1)
cmd = [sys.executable, '-c', 'import sys; open(sys.argv[1], "rb", buffering=0).read(1)', sys.argv[3]]
print(json.dumps(worker_guard.spawn(cmd, timeout=30, worker=sys.argv[4], pool='free',
                                    harness='opencode', vendor='deepseek')))
'''


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, 'ACTIVE', tmp_path / 'active')
    monkeypatch.setattr(guard, 'SLOTS', tmp_path / 'slots')
    monkeypatch.setattr(guard, 'memory', lambda: None)
    monkeypatch.setattr(guard, 'contain', lambda *args: [])
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    return tmp_path


def put_record(pool, worker, pid=None, start_time=None):
    if pid is None:
        pid = os.getpid()
    if start_time is None:
        start_time = guard.process_start_time(pid)
    guard.ACTIVE.mkdir(exist_ok=True)
    path = guard.ACTIVE / f'{pool}.json'
    path.write_text(json.dumps(dict(worker=worker, pool=pool, harness='opencode', vendor='deepseek',
                                    pid=pid, start_time=start_time)), encoding='utf-8', newline='\n')
    return path


def test_two_callers_race_for_one_pool_and_another_pool_can_run(state, monkeypatch):
    gate = state / 'release'
    os.mkfifo(gate)
    fd = os.open(gate, os.O_RDWR | os.O_NONBLOCK)
    callers = []
    try:
        for worker in ('deepseek', 'nemotron'):
            proc = subprocess.Popen([sys.executable, '-c', CALLER, str(workers.ROOT / 'core/tools'),
                                     str(state), str(gate), worker], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
            callers.append(proc)
        for proc in callers:
            proc.stdin.write('1')
            proc.stdin.flush()
        ready, _, _ = select.select([p.stdout for p in callers], [], [], 10)
        assert len(ready) == 1
        loser = next(p for p in callers if p.stdout in ready)
        winner = next(p for p in callers if p is not loser)
        code, _, message = json.loads(loser.communicate(timeout=5)[0])
        assert code == guard.BUSY == 75 and 'pool free is busy' in message
        active, = workers.active_workers()
        assert active == dict(worker=winner.args[-1], pool='free', harness='opencode', vendor='deepseek',
                              pid=active['pid'], start_time=guard.process_start_time(active['pid']))
        assert active['pid'] not in (os.getpid(), winner.pid, loser.pid)
        assert type(active['start_time']) is int

        cmd = [sys.executable, '-c', 'print("answer")']
        monkeypatch.setattr(guard, 'MAX_LIVE', 1)
        assert guard.spawn(cmd)[0] == guard.BUSY
        assert guard.spawn(cmd, pool='agy-gemini-pro')[0] == guard.BUSY
        monkeypatch.setattr(guard, 'MAX_LIVE', 2)
        assert guard.spawn(cmd, pool='agy-gemini-pro')[:2] == (0, 'answer\n')
        assert workers.busy_pools() == {'free'} and winner.poll() is None
        os.write(fd, b'1')
        assert json.loads(winner.communicate(timeout=5)[0])[0] == 0
        assert not list(guard.ACTIVE.iterdir())
    finally:
        os.write(fd, b'11')
        os.close(fd)
        for proc in callers:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)


def test_read_reaps_a_dead_pid_and_a_recycled_pid_and_keeps_a_match():
    with subprocess.Popen([sys.executable, '-c', 'pass']) as dead:
        dead.wait()
    gone = put_record('free', 'deepseek', pid=dead.pid, start_time=1)
    reused = put_record('codex', 'sol', pid=os.getpid(), start_time=guard.process_start_time(os.getpid()) + 1)
    match = put_record('agy-gemini-pro', 'neon')
    partial = guard.ACTIVE / 'partial.json'
    partial.write_text('{', encoding='utf-8', newline='\n')

    assert workers.busy_pools() == {'agy-gemini-pro'}
    assert match.exists() and not any(p.exists() for p in (gone, reused, partial))


def test_process_start_time_reads_stat_field_22_even_when_the_name_contains_a_parenthesis(monkeypatch):
    fields = ' '.join(str(n) for n in range(4, 53))
    monkeypatch.setattr(type(guard.ACTIVE), 'read_bytes', lambda path: f'123 (worker ) name) S {fields}\n'.encode())
    assert guard.process_start_time(123) == 22


def test_unavailable_process_start_time_keeps_existing_claims_and_refuses_new_ones(state, monkeypatch):
    existing = put_record('free', 'deepseek')
    read_bytes = type(existing).read_bytes

    def unavailable(path):
        if path.match('/proc/*/stat'):
            raise PermissionError(path)
        return read_bytes(path)

    monkeypatch.setattr(type(existing), 'read_bytes', unavailable)
    assert workers.busy_pools() == {'free'} and existing.exists()
    marker = state / 'ran'
    code, _, text = guard.spawn([sys.executable, '-c', f'open({str(marker)!r}, "w")'], pool='codex')
    assert code == guard.BUSY and 'start time' in text and 'codex' in text
    assert not marker.exists() and list(guard.ACTIVE.iterdir()) == [existing]


def test_active_record_is_released_after_timeout():
    code, _, text = guard.spawn([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=1, pool='free')
    assert code == 124 and 'timed out' in text
    assert not list(guard.ACTIVE.iterdir())


@pytest.mark.parametrize(('partial', 'expected'), [('partial', 'partial'), (b'partial\xff', 'partial\ufffd'), (None, '')])
def test_guard_deadline_preserves_partial_output_and_releases_pool(monkeypatch, partial, expected):
    def missed_deadline(self, *, timeout):
        assert workers.busy_pools() == {'free'}
        raise subprocess.TimeoutExpired(self.args, timeout, output=partial)

    monkeypatch.setattr(subprocess.Popen, 'communicate', missed_deadline)
    code, output, error = guard.spawn([sys.executable, '-c', 'pass'], timeout=1, pool='free')
    assert (code, output) == (124, expected)
    assert 'the guard missed its deadline' in error
    assert not list(guard.ACTIVE.iterdir())


def test_active_record_is_released_when_the_caller_raises(monkeypatch):
    def failed_communication(*args, **kwargs):
        assert workers.busy_pools() == {'free'}
        raise RuntimeError('caller failed')

    monkeypatch.setattr(subprocess.Popen, 'communicate', failed_communication)
    with pytest.raises(RuntimeError, match='caller failed'):
        guard.spawn([sys.executable, '-c', 'import time; time.sleep(30)'], pool='free')
    assert not list(guard.ACTIVE.iterdir())

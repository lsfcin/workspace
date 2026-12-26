# Active-worker pool locks (PID, start_time), reaping, and cap=2/pool tests.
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
cmd = [sys.executable, '-c', 'import sys; g = sys.argv[1]; open(g + ".up", "wb", buffering=0).write(b"1"); open(g, "rb", buffering=0).read(1)', sys.argv[3]]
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


def put_record(pool, worker, pid=None, start_time=None, *, filename=None):
    if pid is None:
        pid = os.getpid()
    if start_time is None:
        start_time = guard.process_start_time(pid)
    guard.ACTIVE.mkdir(exist_ok=True)
    path = guard.ACTIVE / (filename or f'{pool}-{worker}-{os.urandom(2).hex()}.json')
    path.write_text(json.dumps(dict(worker=worker, pool=pool, harness='opencode', vendor='deepseek',
                                    pid=pid, start_time=start_time)), encoding='utf-8', newline='\n')
    return path


def _open_up(gate):
    """The channel on which each worker of this gate says it started; its admission is recorded before that."""
    os.mkfifo(f'{gate}.up')
    return os.open(f'{gate}.up', os.O_RDWR | os.O_NONBLOCK)


def _wait_up(up, n=1):
    for _ in range(n):
        assert select.select([up], [], [], 20)[0], 'a worker never started'
        assert os.read(up, 1) == b'1'


def _start_caller(state, gate, worker):
    return subprocess.Popen(
        [sys.executable, '-c', CALLER, str(workers.ROOT / 'core/tools'), str(state), str(gate), worker],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
    )


def test_two_callers_admitted_third_refused_and_another_pool_can_run(state, monkeypatch):
    gate = state / 'release'
    os.mkfifo(gate)
    fd = os.open(gate, os.O_RDWR | os.O_NONBLOCK)
    up = _open_up(gate)
    callers = []
    try:
        for worker in ('deepseek', 'nemotron'):
            proc = _start_caller(state, gate, worker)
            callers.append(proc)
            proc.stdin.write('1')
            proc.stdin.flush()
        _wait_up(up, 2)
        active = workers.active_workers()
        assert len(active) == 2
        assert {r['worker'] for r in active} == {'deepseek', 'nemotron'}
        for row in active:
            assert row['pool'] == 'free' and row['harness'] == 'opencode' and row['vendor'] == 'deepseek'
            assert row['pid'] not in (os.getpid(), *(p.pid for p in callers))
            assert type(row['start_time']) is int and row['start_time'] == guard.process_start_time(row['pid'])

        cmd = [sys.executable, '-c', 'print("answer")']
        code, _, message = guard.spawn(cmd, worker='qwen', pool='free')
        assert code == guard.BUSY == 75 and 'pool free is busy' in message
        monkeypatch.setattr(guard, 'MAX_LIVE', 2)
        assert guard.spawn(cmd)[0] == guard.BUSY
        assert guard.spawn(cmd, pool='agy-gemini-pro')[0] == guard.BUSY
        monkeypatch.setattr(guard, 'MAX_LIVE', 3)
        assert guard.spawn(cmd, pool='agy-gemini-pro')[:2] == (0, 'answer\n')
        assert workers.busy_pools() == {'free'} and all(p.poll() is None for p in callers)
        os.write(fd, b'11')
        for proc in callers:
            assert json.loads(proc.communicate(timeout=5)[0])[0] == 0
        assert not list(guard.ACTIVE.iterdir())
    finally:
        os.write(fd, b'11')
        os.close(fd)
        os.close(up)
        for proc in callers:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)


def test_two_admissions_for_last_place_give_exactly_one_winner(state):
    put_record('free', 'first')
    gate = state / 'release'
    os.mkfifo(gate)
    fd = os.open(gate, os.O_RDWR | os.O_NONBLOCK)
    callers = []
    try:
        for worker in ('deepseek', 'nemotron'):
            callers.append(_start_caller(state, gate, worker))
        for proc in callers:
            proc.stdin.write('1')
            proc.stdin.flush()
        ready, _, _ = select.select([p.stdout for p in callers], [], [], 10)
        assert len(ready) == 1
        loser = next(p for p in callers if p.stdout in ready)
        winner = next(p for p in callers if p is not loser)
        code, _, message = json.loads(loser.communicate(timeout=5)[0])
        assert code == guard.BUSY == 75 and 'pool free is busy' in message
        assert workers.busy_pools() == {'free'} and winner.poll() is None
        os.write(fd, b'1')
        assert json.loads(winner.communicate(timeout=5)[0])[0] == 0
    finally:
        os.write(fd, b'11')
        os.close(fd)
        for proc in callers:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)


def test_one_of_two_dies_and_a_new_one_is_admitted(state):
    gate1, gate2 = state / 'g1', state / 'g2'
    os.mkfifo(gate1)
    os.mkfifo(gate2)
    up1, up2 = _open_up(gate1), _open_up(gate2)
    fd1 = os.open(gate1, os.O_RDWR | os.O_NONBLOCK)
    fd2 = os.open(gate2, os.O_RDWR | os.O_NONBLOCK)
    p1 = _start_caller(state, gate1, 'deepseek')
    p2 = _start_caller(state, gate2, 'nemotron')
    try:
        for p in (p1, p2):
            p.stdin.write('1')
            p.stdin.flush()
        _wait_up(up1)
        _wait_up(up2)
        assert workers.busy_pools() == {'free'}
        os.write(fd1, b'1')
        assert json.loads(p1.communicate(timeout=5)[0])[0] == 0
        assert workers.busy_pools() == set() and len(workers.active_workers()) == 1
        assert guard.spawn([sys.executable, '-c', 'print("answer")'], worker='qwen', pool='free')[:2] == (0, 'answer\n')
        os.write(fd2, b'1')
        assert json.loads(p2.communicate(timeout=5)[0])[0] == 0
    finally:
        os.write(fd1, b'1')
        os.write(fd2, b'1')
        os.close(fd1)
        os.close(fd2)
        os.close(up1)
        os.close(up2)
        for p in (p1, p2):
            if p.poll() is None:
                p.kill()
            p.communicate(timeout=5)


def test_read_reaps_a_dead_pid_and_a_recycled_pid_and_keeps_a_match():
    with subprocess.Popen([sys.executable, '-c', 'pass']) as dead:
        dead.wait()
    gone = put_record('free', 'deepseek', pid=dead.pid, start_time=1, filename='free.json')
    reused = put_record('codex', 'sol', pid=os.getpid(), start_time=guard.process_start_time(os.getpid()) + 1)
    match1 = put_record('agy-gemini-pro', 'neon')
    match2 = put_record('agy-gemini-pro', 'helium')
    partial = guard.ACTIVE / 'partial.json'
    partial.write_text('{', encoding='utf-8', newline='\n')

    assert workers.busy_pools() == {'agy-gemini-pro'}
    assert match1.exists() and match2.exists() and not any(p.exists() for p in (gone, reused, partial))


def test_process_start_time_reads_stat_field_22_even_when_the_name_contains_a_parenthesis(monkeypatch):
    fields = ' '.join(str(n) for n in range(4, 53))
    monkeypatch.setattr(type(guard.ACTIVE), 'read_bytes', lambda path: f'123 (worker ) name) S {fields}\n'.encode())
    assert guard.process_start_time(123) == 22


def test_unavailable_process_start_time_keeps_existing_claims_and_refuses_new_ones(state, monkeypatch):
    existing = {put_record('free', 'deepseek'), put_record('free', 'nemotron')}
    read_bytes = type(next(iter(existing))).read_bytes

    def unavailable(path):
        if path.match('/proc/*/stat'):
            raise PermissionError(path)
        return read_bytes(path)

    monkeypatch.setattr(type(next(iter(existing))), 'read_bytes', unavailable)
    assert workers.busy_pools() == {'free'} and all(p.exists() for p in existing)
    marker = state / 'ran'
    code, _, text = guard.spawn([sys.executable, '-c', f'open({str(marker)!r}, "w")'], pool='codex')
    assert code == guard.BUSY and 'start time' in text and 'codex' in text
    assert not marker.exists() and set(guard.ACTIVE.iterdir()) == existing


def test_active_record_is_released_after_timeout():
    code, _, text = guard.spawn([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=1, pool='free')
    assert code == 124 and 'timed out' in text
    assert not list(guard.ACTIVE.iterdir())


@pytest.mark.parametrize(('partial', 'expected'), [('partial', 'partial'), (b'partial\xff', 'partial\ufffd'), (None, '')])
def test_guard_deadline_preserves_partial_output_and_releases_pool(monkeypatch, partial, expected):
    existing = put_record('free', 'deepseek')

    def missed_deadline(self, *, timeout):
        assert workers.busy_pools() == {'free'}
        raise subprocess.TimeoutExpired(self.args, timeout, output=partial)

    monkeypatch.setattr(subprocess.Popen, 'communicate', missed_deadline)
    code, output, error = guard.spawn([sys.executable, '-c', 'pass'], timeout=1, pool='free')
    assert (code, output) == (124, expected)
    assert 'the guard missed its deadline' in error
    assert list(guard.ACTIVE.iterdir()) == [existing]


def test_active_record_is_released_when_the_caller_raises(monkeypatch):
    existing = put_record('free', 'deepseek')

    def failed_communication(*args, **kwargs):
        assert workers.busy_pools() == {'free'}
        raise RuntimeError('caller failed')

    monkeypatch.setattr(subprocess.Popen, 'communicate', failed_communication)
    with pytest.raises(RuntimeError, match='caller failed'):
        guard.spawn([sys.executable, '-c', 'import time; time.sleep(30)'], pool='free')
    assert list(guard.ACTIVE.iterdir()) == [existing]

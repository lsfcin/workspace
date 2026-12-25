"""Exercise saved plan steps through the PreToolUse hook."""
import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from test_plan_gate import ASK, _run_hook, _write_run, env  # noqa: F401

PLAN_ID = '20261225-120000-abc1234567'
BLOCKED = {'id': 'blocked', 'kind': 'worker', 'route': '-'}
HUMAN = {'id': 'review', 'kind': 'human', 'route': 'human'}
DETERMINISTIC = {'id': 'check', 'kind': 'deterministic', 'route': 'deterministic'}
RUNNABLE = {'id': 'edit', 'kind': 'worker', 'route': 'sol'}


@pytest.fixture(params=[('Bash', ASK), ('Agent', {'prompt': 'do work'})], ids=['delegate', 'subagent'])
def gated_call(request):
    return request.param


def _save_plan(state: Path, *steps: dict, age_h: int = 0) -> None:
    plans = state / 'plans'
    plans.mkdir(exist_ok=True)
    path = plans / f'{PLAN_ID}.json'
    path.write_text(json.dumps({
        'plan_id': PLAN_ID,
        'created_at': (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=age_h)).isoformat(),
        'steps': steps,
    }), encoding='utf-8', newline='\n')


def _assert_plan_blocked(result: subprocess.CompletedProcess, blocked_step: str | None = None) -> None:
    assert result.returncode == 2, result.stderr
    assert f'{PLAN_ID} has no runnable worker step' in result.stderr
    action = f'--reroute {PLAN_ID} {blocked_step} <worker>' if blocked_step else '<spec.json>'
    assert f'`core/run tools/delegate/ask plan {action}`' in result.stderr
    assert 'core/run tools/delegate/ask read "<task>"' in result.stderr
    assert 'ask Lucas for `--waive`' in result.stderr
    assert 'without an active ask plan' not in result.stderr


@pytest.mark.parametrize('steps', [
    (BLOCKED,), (HUMAN,), (DETERMINISTIC,), (BLOCKED, HUMAN),
], ids=['blocked-worker', 'human', 'deterministic', 'blocked-worker-and-human'])
def test_recent_plan_without_runnable_worker_blocks(env, gated_call, steps):
    _save_plan(env, *steps)
    _assert_plan_blocked(_run_hook(*gated_call), BLOCKED['id'] if BLOCKED in steps else None)


@pytest.mark.parametrize('worker', [RUNNABLE, BLOCKED], ids=['routed', 'blocked'])
def test_completed_worker_does_not_unlock_pending_deterministic_step(env, gated_call, worker):
    _save_plan(env, worker, DETERMINISTIC)
    _write_run(env, PLAN_ID, worker['id'], 'ok')
    _assert_plan_blocked(_run_hook(*gated_call))


@pytest.mark.parametrize('steps', [
    (BLOCKED, RUNNABLE), ({'id': 'legacy'},),
], ids=['runnable-worker', 'legacy-step'])
def test_runnable_worker_unlocks_recent_plan(env, gated_call, steps):
    _save_plan(env, *steps)
    result = _run_hook(*gated_call)
    assert result.returncode == 0, result.stderr


def test_expired_plan_keeps_missing_plan_message(env, gated_call):
    _save_plan(env, BLOCKED, age_h=13)
    result = _run_hook(*gated_call)
    assert result.returncode == 2, result.stderr
    assert 'without an active ask plan from the last 12 h' in result.stderr
    assert PLAN_ID not in result.stderr


def test_rerouting_blocked_worker_unlocks_plan(env, gated_call):
    _save_plan(env, BLOCKED)
    _assert_plan_blocked(_run_hook(*gated_call), BLOCKED['id'])
    _save_plan(env, {**BLOCKED, 'route': 'sol'})
    result = _run_hook(*gated_call)
    assert result.returncode == 0, result.stderr


def test_routed_critic_waits_for_blocked_author(env, gated_call):
    author = {**BLOCKED, 'id': 'A', 'role': 'coder'}
    critic = {**RUNNABLE, 'id': 'B', 'role': 'critic', 'depends_on': ['A']}
    _save_plan(env, author, critic)
    _assert_plan_blocked(_run_hook(*gated_call), 'A')
    _save_plan(env, {**author, 'route': 'sol'}, critic)
    result = _run_hook(*gated_call)
    assert result.returncode == 0, result.stderr
    _write_run(env, PLAN_ID, 'A', 'ok')
    result = _run_hook(*gated_call)
    assert result.returncode == 0, result.stderr

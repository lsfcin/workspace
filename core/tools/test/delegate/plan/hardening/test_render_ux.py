# Tests for the compact plan-diff table and aligned quota bars.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'delegate'))

import plan_render  # noqa: E402


def _plan():
    return {'plan_id': 'p', 'steps': [
        {'id': 'a', 'role': 'coder', 'route': 'sol', 'pool': 'codex'},
        {'id': 'b', 'role': 'coder', 'route': 'sol', 'pool': 'codex'},
        {'id': 'c', 'role': 'coder', 'route': 'sol', 'pool': 'codex'}]}


def test_diff_single_worker_column():
    runs = [{'step_id': 'a', 'status': 'ok', 'route': 'sol', 'pool': 'codex', 'actual_s': 601.684},
            {'step_id': 'b', 'status': 'ok', 'route': 'hydrogen', 'pool': 'x', 'actual_s': 2}]
    rows = plan_render.format_plan_diff(_plan(), runs).splitlines()
    assert rows[0] == '| ID | Role | Worker | Status | Time |'
    assert rows[2] == '| a | coder | sol (codex) | ok | 601.7s |'
    assert rows[3] == '| b | coder | sol → hydrogen | ok | 2.0s |'
    assert rows[4] == '| c | coder | sol (codex) | - | - |'


def test_quota_bars_first_and_aligned():
    out = plan_render.format_quota_thermometer({
        'codex': {'used_5h_pct': 11.1, 'used_pct': 5, 'source': 's'},
        'zed': {'used_pct': 100}}).splitlines()
    assert out[0] == '| 5h | Weekly | Pool | Source |'
    assert out[2].startswith('|  11.1% █░░░░░░░░░ |   5.0% ░░░░░░░░░░ | codex')
    assert out[3].startswith('|      -            | 100.0% ██████████ | zed')

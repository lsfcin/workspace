# Tests for quote-anchored routing of small (level low) models in plan.choose and the quoter role.
import subprocess
import sys

import pytest

import plan
from test_plan_pool import make_plan, route, step
from test_delegation import _tool  # noqa: F401  (keeps the shared conftest path set up)

SMALL = {**route('claude-low', 'claude-code', 'anthropic', job='describe'), 'level': 'low'}
FREE = route('deepseek', 'free', 'deepseek', job='describe', cost='free')


def test_quoter_role_is_listed_with_a_quote_only_pre_prompt():
    lines = (plan.Path(plan.__file__).with_name('roles.txt')).read_text(encoding='utf-8').splitlines()
    pre = dict(line.split('\t', 1) for line in lines if line and not line.startswith('#'))['quoter']
    assert 'verbatim quotes' in pre and 'none found' in pre


@pytest.mark.parametrize('extra', [{'role': 'quoter'}, {'role': 'gatherer', 'anchored': True}])
def test_anchored_step_prefers_the_small_model(tmp_path, extra):
    p = make_plan(tmp_path, [FREE, SMALL], step('A', **extra))
    assert p['steps'][0]['route'] == 'claude-low'


FREE_LOW = {**route('local', 'free', 'local', job='describe', cost='free'), 'level': 'low'}


def test_anchored_step_orders_free_low_then_low_then_free(tmp_path):
    assert make_plan(tmp_path, [FREE, SMALL, FREE_LOW], step('A', role='quoter'))['steps'][0]['route'] == 'local'
    assert make_plan(tmp_path, [FREE, SMALL], step('B', role='quoter'))['steps'][0]['route'] == 'claude-low'
    assert make_plan(tmp_path, [FREE], step('C', role='quoter'))['steps'][0]['route'] == 'deepseek'


def test_unanchored_step_takes_a_small_model_only_for_describe_roles(tmp_path):
    p = make_plan(tmp_path, [SMALL], step('A', role='gatherer'), step('B', role='summarizer'),
                  step('C', role='advocate'), step('D', role='mediator', anchored=False))
    assert [s['route'] for s in p['steps']] == ['claude-low', 'claude-low', '-', '-']
    assert make_plan(tmp_path, [SMALL], step('E', role='advocate', anchored=True))['steps'][0]['route'] == 'claude-low'


def test_rate_worker_cli_rates_a_row_then_prints_the_board(tmp_path):
    log = tmp_path / 'delegations.tsv'
    log.write_text('2026-12-03T10:00\tdraft\tok\tdeepseek: ok on try 1\t0\t1\tgoal\n', encoding='utf-8', newline='\n')
    tool = plan.Path(plan.__file__).with_name('score.py')
    done = subprocess.run([sys.executable, str(tool), '--score', str(log), '--rate-worker', 'last', '-1', 'quote invented'],
                          capture_output=True, text=True, encoding='utf-8', check=False)
    assert done.returncode == 0 and 'deepseek  draft  n=1  net=-1 — quote invented' in done.stdout
    assert subprocess.run([sys.executable, str(tool), '--score', str(log), '--rate-worker', 'last'],
                          capture_output=True, text=True, encoding='utf-8', check=False).returncode == 2


@pytest.mark.parametrize('role', ['coder', 'critic'])
def test_anchor_does_not_unlock_small_models_for_code_or_review(tmp_path, role):
    p = make_plan(tmp_path, [SMALL], step('A', role=role, anchored=True))
    assert p['steps'][0]['route'] == '-'


def test_small_model_still_obeys_sensitive_gate(tmp_path):
    p = make_plan(tmp_path, [SMALL], step('A', role='quoter', sensitive=True))
    assert p['steps'][0]['route'] == '-'

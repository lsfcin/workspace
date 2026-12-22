# Tests for plan-free read-only `ask read` router (`read_route.py` and `ask` dispatch).
import runpy

import pytest

import delegation
import pool
import read_route
import workers
from conftest import WORKSPACE_ROOT

ROLES = {'gatherer', 'scout', 'triage', 'critic'}
WORKS = lambda: {'survey', 'search', 'review', 'draft', 'test'}  # noqa: E731


def _candidates():
    return [
        {'worker': 'free-scout', 'harness': 'opencode', 'vendor': 'openrouter', 'level': 'low',
         'pool': 'openrouter', 'id': 'openrouter/free', 'cost': 'free', 'tools': 'tools', 'depleted': '-'},
        {'worker': 'paid-med', 'harness': 'codex', 'vendor': 'openai', 'level': 'medium',
         'pool': 'codex', 'id': 'gpt-5', 'cost': 'paid', 'tools': 'tools', 'depleted': '-'},
    ]


@pytest.fixture
def read_env(tmp_path, monkeypatch):
    state = tmp_path / 'state'
    state.mkdir()
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(state))
    monkeypatch.setattr(workers, 'ROOT', tmp_path)
    monkeypatch.setattr(workers, 'catalog', _candidates)
    (tmp_path / 'notes.md').write_text('hello\n', encoding='utf-8', newline='\n')
    return tmp_path, state


def test_dry_run_selects_route_without_executing(read_env, capsys):
    called = []
    code = read_route.cli(
        ['read', 'Find where auth lives', '--work', 'search', '--dry-run'],
        lambda step, root: called.append(step) or {'status': 'ok'},
        ROLES,
        WORKS,
    )
    assert code == 0
    assert called == []
    out = capsys.readouterr().out
    assert 'dry-run:' in out
    assert 'free-scout' in out


def test_executes_read_only_answer_contract_via_run_step(read_env):
    seen = []

    def fake_run_step(step, root):
        seen.append((step, root))
        return {'status': 'ok'}

    code = read_route.cli(
        ['read', 'Survey auth flow', '--role', 'gatherer', '--work', 'survey', '--read', 'notes.md'],
        fake_run_step,
        ROLES,
        WORKS,
    )
    assert code == 0
    assert len(seen) == 1
    step, root = seen[0]
    assert root == read_env[0]
    assert step['role'] == 'gatherer'
    assert step['write_paths'] == []
    assert step['read_paths'] == ['notes.md']
    assert step['route'] == 'free-scout'
    parsed = delegation.parse(step['contract'])
    assert parsed['return'] == 'answer'
    assert parsed['write_paths'] == []
    assert parsed['checks'] == []
    assert parsed['read_paths'] == ['notes.md']


@pytest.mark.parametrize('status,expected', [('ok', 0), ('fail', 1), ('busy', workers.BUSY)])
def test_exit_code_reflects_run_step_status(read_env, status, expected):
    code = read_route.cli(
        ['read', 'Survey auth flow'],
        lambda step, root: {'status': status},
        ROLES,
        WORKS,
    )
    assert code == expected


@pytest.mark.parametrize('bad_args', [
    ['read', 'Edit code', '--role', 'coder'],
    ['read', 'Draft doc', '--work', 'draft'],
])
def test_rejects_non_read_only_role_or_work(read_env, bad_args):
    with pytest.raises(SystemExit):
        read_route.cli(bad_args, lambda s, r: {'status': 'ok'}, ROLES, WORKS)


def test_real_roles_restricts_to_existing_read_roles(read_env):
    real_roles = delegation.load_roles(WORKSPACE_ROOT / 'core' / 'roles')
    assert read_route.cli(['read', 'Survey auth', '--dry-run'], lambda s, r: {'status': 'ok'}, real_roles, WORKS) == 0
    assert read_route.cli(['read', 'Review diff', '--role', 'critic', '--work', 'review', '--dry-run'],
                          lambda s, r: {'status': 'ok'}, real_roles, WORKS) == 0
    with pytest.raises(SystemExit):
        read_route.cli(['read', 'Missing role', '--role', 'scout'], lambda s, r: {'status': 'ok'}, real_roles, WORKS)


def test_blocked_when_no_eligible_route(read_env, monkeypatch, capsys):
    monkeypatch.setattr(workers, 'catalog', lambda: [])
    code = read_route.cli(['read', 'Find foo'], lambda s, r: {'status': 'ok'}, ROLES, WORKS)
    assert code == 1
    assert 'blocked:' in capsys.readouterr().err


def test_blocked_after_three_recent_failures(read_env, monkeypatch, capsys):
    _, state = read_env
    monkeypatch.setattr(workers, 'catalog', lambda: [_candidates()[0]])
    (state / 'workers.tsv').write_text(
        f'{pool.utc().isoformat()}\tfree-scout\tmodel\tgatherer\tfail\t30\n' * 3,
        encoding='utf-8', newline='\n',
    )
    assert read_route.cli(['read', 'Find foo', '--dry-run'], None, ROLES, WORKS) == 1
    assert 'broken: 0 ok calls' in capsys.readouterr().err


def test_ask_main_dispatches_read_subcommand(read_env, monkeypatch):
    seen = []
    monkeypatch.setattr(read_route, 'cli', lambda argv, run_step, roles, works: seen.append(argv) or 0)
    tool = runpy.run_path(str(WORKSPACE_ROOT / 'core/tools/delegate/ask'))
    assert tool['main'](['read', 'Survey X', '--dry-run']) == 0
    assert seen == [['read', 'Survey X', '--dry-run']]

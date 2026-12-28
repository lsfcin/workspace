# Orchestration diff table, roundup cleanup, and quota thermometer rendering tests.
import cleanup
import plan
import plan_render
import pool
from conftest import WORKSPACE_ROOT
from test_plan_diff import logged
from test_plan_pool import NOW, make_plan, route, step


def test_diff_dedup_skips_unplanned_and_calibrates(tmp_path, monkeypatch):
    # Session env: load_plan resolves implicit lookups per session since 2026-12-22 (d9154b40).
    monkeypatch.setenv('WOS_SESSION_ID', 'dedup')
    candidates = [route('author', 'paid', 'a')]
    p = make_plan(tmp_path, candidates, step('A'), step('B'), step('C'))
    pool.append_run(tmp_path, logged(p, 'A', 'author', 90, 9000, retries=1, critic_verdict='fail'))
    pool.append_run(tmp_path, logged(p, 'outside', 'other', 240, '-', status='fail'))
    (tmp_path / 'workers.tsv').write_text(
        '2026-12-15T11:00:00Z\tauthor\tmodel\tcoder\tok\t3\n'
        '2026-12-15T12:01:00Z\tauthor\tmodel\tcoder\tfail\t15\n'
        '2026-12-15T12:02:00Z\tauthor\tmodel\tcoder\tok\t90\t\t-\t9000\n'
        '2026-12-15T12:05:00Z\tauthor\tmodel\tcoder\tok\t110\t\t-\t11000\n', encoding='utf-8', newline='\n')
    diff = plan.diff_plan(state_dir=tmp_path, apply_calibration=True, now=NOW)
    assert 'planned=3 executed=2' in diff and 'skipped=1 (C)' in diff and 'unplanned=1' in diff
    assert 'retries=1 failures=1 critic_rejections=1' in diff and len(diff.splitlines()) <= 12
    assert diff.split('\n\n')[1].splitlines() == [
        '| ID | Role | Worker | Status | Time |',
        '|---|---|---|---|---:|',
        '| A | coder | author (paid) | ok | 90.0s |',
        '| B | coder | author (paid) | ok | 110.0s |',
        '| C | coder | author (paid) | - | - |',
    ]
    rows = pool.read_table(tmp_path / 'plan_calibration.tsv')
    assert rows[0]['n'] == '2'
    calibrated = make_plan(tmp_path, candidates, step('new'))['steps'][0]
    assert (calibrated['expect_s'], calibrated['cap_s']) == (100, 160)
    assert (calibrated['expect_tok'], calibrated['cap_tok']) == (10000, 11000)


def test_roundup_plan_diff_keeps_full_markdown_table(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('WOS_DELEGATE_STATE', str(tmp_path))
    monkeypatch.setenv('WOS_SESSION_ID', 'roundup-diff')  # implicit lookups are per session (d9154b40)
    monkeypatch.setenv('WOS_FIRES_PATH', str(tmp_path / 'fires.tsv'))
    p = make_plan(tmp_path, [], *(step(f'S{i}', kind='deterministic') for i in range(8)))
    cleanup.plan_diff(WORKSPACE_ROOT)
    assert capsys.readouterr().out == '[Plan diff]\n' + plan.diff_plan(p['plan_id'], state_dir=tmp_path) + '\n'


def test_quota_thermometer_formats_metered_pools():
    quotas = {
        'free': {'used_pct': '0', 'source': 'seed'},
        'unsampled': {'used_5h_pct': '-', 'used_pct': 'NaN'},
        'codex': {'used_5h_pct': '82.5', 'used_pct': '20', 'source': 'codex-session'},
        'claude-code': {'used_pct': '0', 'source': 'claude|statusline'},
        'agy-3p': {'used_5h_pct': '105', 'used_pct': ''},
    }
    none = ' ' * 5 + '-' + ' ' * 11
    assert plan_render.format_quota_thermometer(quotas).splitlines() == [
        '| 5h | Weekly | Pool | Source |',
        '|---|---|---|---|',
        f'| 105.0% ██████████ | {none} | agy-3p | - |',
        f'| {none} |   0.0% ░░░░░░░░░░ | claude-code | claude&#124;statusline |',
        '|  82.5% ████████░░ |  20.0% ██░░░░░░░░ | codex | codex-session |',
    ]


def test_roundup_cleanup_reads_quota_snapshot(tmp_path, capsys):
    path = tmp_path / 'core/state/pools.tsv'
    cleanup.cleanup(tmp_path)
    assert capsys.readouterr().out == ''
    path.parent.mkdir(parents=True)
    path.write_bytes(b'\xff')
    cleanup.cleanup(tmp_path)
    assert capsys.readouterr().out == ''
    path.write_text('wrong-header\tused_pct\ncodex\t30\n', encoding='utf-8', newline='\n')
    cleanup.cleanup(tmp_path)
    assert capsys.readouterr().out == ''
    pool.save_pools({'codex': {'used_5h_pct': '30', 'source': 'codex-session'}}, path)
    cleanup.cleanup(tmp_path)
    assert capsys.readouterr().out == '[Quota]\n\n' + plan_render.format_quota_thermometer(pool.load_pools(path)) + '\n'


def test_diff_handles_missing_plan_short_rows_and_waive(tmp_path):
    assert plan.diff_plan('missing-plan', state_dir=tmp_path) == 'plan-diff: no plans found'
    candidates = [route('author', 'paid', 'a')]
    p = make_plan(tmp_path, candidates, step('A'), step('B'))
    # Short row without critic_verdict column (csv.DictReader produces None)
    (tmp_path / 'plan_runs.tsv').write_text(
        '\t'.join(pool.RUNS) + '\n'
        + f'{p["plan_id"]}\tA\tcoder\tauthor\tpaid\t180\t90\t45000\t5000\tok\t0\n',
        encoding='utf-8', newline='\n')
    waived = plan.waive_plan(p['plan_id'], 'B', state_dir=tmp_path)
    assert waived == ['B']
    diff = plan.diff_plan(p['plan_id'], state_dir=tmp_path)
    assert 'planned=2 executed=2' in diff and 'skipped=0' in diff and 'failures=0' in diff
    assert '| B | coder | author (paid) | waived | - |' in diff

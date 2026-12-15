# Test zero-token deterministic ROI, rework proxy, soaking, and 7d worker-mix report.
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import determinism_report
import soaking
from conftest import WORKSPACE_ROOT

CLI = WORKSPACE_ROOT / 'core/tools/wos/close/determinism-roi'


def test_empty_repo_and_missing_state_files(tmp_path, monkeypatch):
    monkeypatch.delenv('WOS_FIRES_PATH', raising=False)
    monkeypatch.delenv('WOS_SESSION_STATE', raising=False)
    report = determinism_report.build_report(tmp_path)
    assert report['fires']['total'] == 0
    assert report['fires']['sessions'] == 0
    assert report['fires']['saved_tokens'] == 0
    assert report['rework']['runs'] == 0
    assert report['worker_mix']['total'] == 0
    lines = determinism_report.format_report(report)
    assert lines[0] == '[Determinism ROI]'
    assert any('fires: 0 across 0 distinct session(s)' in line for line in lines)
    assert any('worker-mix (7d): total=0 | none' in line for line in lines)


def test_fires_distinct_sessions_and_transparent_token_savings(tmp_path):
    fires = tmp_path / 'fires.tsv'
    soaking.register('lut-redirect', path=fires)
    for placeholder in ('', '-', 'register'):
        soaking.record_fire('lut-redirect', placeholder, kind='state', path=fires)
    soaking.record_fire('lut-redirect', 'sess-a', kind='read', path=fires)
    soaking.record_fire('lut-redirect', 'sess-b', kind='read', path=fires)
    soaking.record_fire('custom-feat', 'sess-a', kind='fire', path=fires)

    report = determinism_report.build_report(tmp_path, fires_path=fires)
    assert report['fires']['total'] == 3
    assert report['fires']['sessions'] == 2
    assert report['fires']['by_feature'] == {
        'lut-redirect': {'fires': 2, 'sessions': 2},
        'custom-feat': {'fires': 1, 'sessions': 1},
    }
    assert report['fires']['saved_tokens'] == 2 * 800 + 300
    assert report['fires']['rates'] == {'custom-feat': 300, 'lut-redirect': 800}

    text = '\n'.join(determinism_report.format_report(report))
    assert 'token-savings: ~1900 tok' in text
    assert 'lut-redirect=800' in text
    assert 'custom-feat=300' in text


def test_rework_proxies_and_7d_worker_mix(tmp_path):
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    recent = (now - timedelta(days=2)).isoformat()
    old = (now - timedelta(days=10)).isoformat()

    runs = tmp_path / 'plan_runs.tsv'
    runs.write_text(
        'plan_id\tstep_id\trole\troute\tpool\texpect_s\tactual_s\texpect_tok\tactual_tok\tstatus\tretries\tcritic_verdict\tts\n'
        f'p1\tS1\tcoder\tsol\tcodex\t10\t9\t100\t-\tok\t0\tpass\t{recent}\n'
        f'p1\tS2\tcoder\thydrogen\tagy-gemini-flash\t10\t12\t100\t-\tfail\t1\tfail\t{recent}\n'
        f'p1\tS2\tcoder\thydrogen\tagy-gemini-flash\t10\t11\t100\t-\tok\t0\tpass\t{recent}\n'
        f'p0\tS1\tcoder\tsol\tcodex\t10\t10\t100\t-\tfail\t2\t-\t{old}\n',
        encoding='utf-8',
        newline='\n',
    )
    workers = tmp_path / 'workers.tsv'
    workers.write_text(
        'ts\tworker\tstatus\n'
        f'{recent}\tclaude-code\tok\n',
        encoding='utf-8',
        newline='\n',
    )

    report = determinism_report.build_report(tmp_path, runs_path=runs, workers_path=workers, days=7, now=now)
    assert report['rework'] == {
        'runs': 4,
        'ok': 2,
        'failures': 2,
        'retries': 3,
        'retried_runs': 2,
        'critic_fails': 1,
        'repeat_steps': 1,
    }
    assert report['worker_mix'] == {
        'days': 7,
        'total': 4,
        'by_worker': {
            'agy-gemini-flash': {'runs': 2, 'ok': 1},
            'claude-code': {'runs': 1, 'ok': 1},
            'codex': {'runs': 1, 'ok': 1},
        },
    }


def test_soaking_status_included_in_report(tmp_path):
    fires = tmp_path / 'fires.tsv'
    (tmp_path / 'ROADMAP.md').write_text(
        '## Soaking\n- [dead-item]\n- [warm-item]\n',
        encoding='utf-8',
        newline='\n',
    )
    soaking.record_fire('warm-item', 'sess-1', path=fires)

    report = determinism_report.build_report(tmp_path, fires_path=fires)
    assert report['soaking']['dead-item']['status'] == 'dead'
    assert report['soaking']['warm-item']['status'] == 'soaking'
    text = '\n'.join(determinism_report.format_report(report))
    assert 'soaking: dead=1 soaking=1 graduated=0' in text
    assert 'DEAD-ON-ARRIVAL (0 fires): dead-item' in text
    assert 'SOAKING (1/2 sessions): warm-item' in text


def test_cli_runs_and_respects_feature_switch(tmp_path):
    out_json = subprocess.run(
        [sys.executable, str(CLI), '--repo', str(tmp_path), '--json'],
        capture_output=True, text=True, encoding='utf-8',
    )
    assert out_json.returncode == 0, out_json.stderr
    data = json.loads(out_json.stdout)
    assert set(data) == {'fires', 'soaking', 'rework', 'worker_mix'}

    out_text = subprocess.run(
        [sys.executable, str(CLI), '--repo', str(tmp_path)],
        capture_output=True, text=True, encoding='utf-8',
    )
    assert out_text.returncode == 0, out_text.stderr
    assert '[Determinism ROI]' in out_text.stdout

    off = subprocess.run(
        [sys.executable, str(CLI), '--repo', str(tmp_path)],
        capture_output=True, text=True, encoding='utf-8',
        env={**os.environ, 'WOS_FEATURES_OFF': 'hook-scoreboard'},
    )
    assert off.returncode == 69
    assert 'hook-scoreboard' in off.stderr

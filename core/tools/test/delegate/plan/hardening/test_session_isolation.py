# Plans from concurrent sessions stay apart.
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3] / 'delegate'))

import plan_ops  # noqa: E402

KEYS = ('WOS_SESSION_ID', 'CLAUDE_SESSION_ID', 'CODEX_THREAD_ID')


def _save(state, pid, session):
    (state / 'plans').mkdir(parents=True, exist_ok=True)
    plan = {'plan_id': pid, 'created_at': '2026-01-01T00:00:00+00:00', 'steps': []}
    if session:
        plan['session_id'] = session
    with (state / 'plans' / f'{pid}.json').open('w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(plan))


def test_load_plan_picks_own_session(tmp_path, monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    _save(tmp_path, '2-b', 'other')
    _save(tmp_path, '1-a', 'mine')
    assert plan_ops.load_plan(tmp_path, None, 'mine')['plan_id'] == '1-a'
    monkeypatch.setenv('WOS_SESSION_ID', 'mine')
    assert plan_ops.load_plan(tmp_path, None)['plan_id'] == '1-a'
    assert plan_ops.load_plan(tmp_path, '2-b')['plan_id'] == '2-b'


def test_load_plan_without_session_takes_newest(tmp_path, monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    _save(tmp_path, '2-b', 'other')
    _save(tmp_path, '1-a', None)
    assert plan_ops.load_plan(tmp_path, None)['plan_id'] == '2-b'

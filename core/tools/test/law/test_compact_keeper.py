# The compaction keeper: speaks at each mark once, again after a compaction, and names the session's own plan.
import importlib.util
import io
import json

from conftest import WORKSPACE_ROOT


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, WORKSPACE_ROOT / path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


keeper = _module('compact_keeper', 'core/hooks/session/compact-keeper.py')


def test_each_mark_speaks_once_and_again_after_the_wipe(tmp_path, monkeypatch):
    monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path))

    def say(ctx):
        return keeper.before(ctx, 300_000, 'abc', tmp_path)
    assert say(239_000) == ''
    assert '240k of 300k' in say(240_000)
    assert say(250_000) == ''
    assert say(276_000) and say(290_000) == ''
    monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'session_id': 'abc'})))
    monkeypatch.delenv('CLAUDE_TOOL_INPUT', raising=False)
    wipe = _module('precompact_wipe', 'core/hooks/session/precompact-wipe.py')
    monkeypatch.setattr(wipe.feature_law, 'is_enabled', lambda _: True)
    wipe.main()
    assert say(290_000) and say(299_000) == ''


def test_the_window_comes_from_the_settings(tmp_path):
    settings = tmp_path / 'settings.json'
    settings.write_text(json.dumps({'modelSettings': {'x': {'autoCompactWindow': 300000}}}), encoding='utf-8', newline='\n')
    assert keeper.window(settings) == 300_000
    assert keeper.window(tmp_path / 'none.json') == 0
    assert keeper.before(900_000, 0, 'abc', tmp_path) == ''


def test_both_messages_name_the_plan_of_the_session(tmp_path, monkeypatch):
    monkeypatch.setenv('WOS_SESSION_STATE', str(tmp_path / 'state'))
    (tmp_path / 'some-words-of-abc.md').write_text('plan', encoding='utf-8', newline='\n')
    assert 'some-words-of-abc.md' in keeper.before(280_000, 300_000, 'abc', tmp_path)
    assert 'some-words-of-abc.md' in keeper.after('abc', tmp_path)
    assert 'ROADMAP' in keeper.after('other', tmp_path)
    assert '/orchestrate' in keeper.after('abc', tmp_path)


def test_a_run_of_reads_and_edits_is_measured_too():
    rows = (WORKSPACE_ROOT / 'core/hooks/gates.txt').read_text(encoding='utf-8').splitlines()
    heard = {row.split('\t')[1] for row in rows if 'compact-keeper' in row and row.startswith('post\t')}
    assert heard == {'shell', 'read', 'write'}

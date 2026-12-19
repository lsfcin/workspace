# T1 real token counts: claude and codex report (tokens, cached), record() stores them in cols 8-9, pool.worker_calls() reads col 8. CLIs faked.
import json
import pathlib
import sys

import pytest

_TOOLS = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_TOOLS))
sys.path.insert(0, str(_TOOLS / 'delegate'))
import pool  # noqa: E402
import workers  # noqa: E402

CLAUDE_USAGE = {'input_tokens': 5, 'output_tokens': 7, 'cache_read_input_tokens': 100, 'cache_creation_input_tokens': 20}
CODEX_LIMIT = "You've hit your usage limit."


def _claude_json(**extra):
    return json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'done', 'usage': CLAUDE_USAGE, **extra})


def _turn(inp, hit, out):
    return json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': inp, 'cached_input_tokens': hit,
                                                           'output_tokens': out, 'reasoning_output_tokens': 1}})


def _fake_codex(monkeypatch, stdout, answer='final', code=0):
    seen = []

    def run(cmd, cwd=None, timeout=0):
        seen.append(cmd)
        if answer:
            pathlib.Path(cmd[cmd.index('-o') + 1]).write_text(answer, encoding='utf-8', newline='\n')
        return code, stdout
    monkeypatch.setattr(workers, 'run', run)
    return seen


def _claude(monkeypatch, stdout, code=0):
    seen = []
    monkeypatch.setattr(workers, 'run', lambda cmd, cwd=None, timeout=0: seen.append(cmd) or (code, stdout))
    return workers.ADAPTERS['claude']('claude', 'm', 'q', '/tmp', 7), seen[0]


def test_tokens_adds_anthropic_cache_fields_in_both_spellings():
    assert workers._tokens({'usage': CLAUDE_USAGE}) == (132, 100)
    assert workers._tokens({'inputTokens': 5, 'outputTokens': 7, 'cacheReadInputTokens': 100,
                            'cacheCreationInputTokens': 20}) == (132, 100)
    assert workers._tokens({'part': {'tokens': {'input': 5, 'output': 2, 'cache': {'read': 11, 'write': 3}}}}) == (21, 11)


def test_claude_reads_result_and_usage_even_with_stderr_appended(monkeypatch):
    out, cmd = _claude(monkeypatch, _claude_json() + '\nwarning on stderr\n')
    assert out == (0, 'done', 132, 100)
    assert cmd[cmd.index('--output-format') + 1] == 'json' and cmd[-1] == 'q'


def test_claude_model_usage_covers_every_model(monkeypatch):
    one = {'inputTokens': 1, 'outputTokens': 2, 'cacheReadInputTokens': 3, 'cacheCreationInputTokens': 4}
    out, _ = _claude(monkeypatch, _claude_json(modelUsage={'a': one, 'b': one}))
    assert out == (0, 'done', 20, 6)


@pytest.mark.parametrize('code, stdout', [(0, 'plain answer'), (1, 'not logged in'), (0, '[1, 2]'), (0, '')])
def test_claude_non_json_falls_back_to_raw_text(monkeypatch, code, stdout):
    assert _claude(monkeypatch, stdout, code)[0] == (code, stdout, 0, 0)


def test_claude_error_reply_is_never_ok_and_keeps_its_tokens(monkeypatch):
    raw = _claude_json(is_error=True, result='usage limit reached')
    assert _claude(monkeypatch, raw)[0] == (1, 'usage limit reached', 132, 100)
    assert _claude(monkeypatch, raw, 1)[0] == (1, f'{raw}\nusage limit reached', 132, 100)


def test_codex_sums_turns_without_adding_cached_input_twice(monkeypatch):
    stream = '\n'.join(['banner', '{"type":"turn.started"}', _turn(100, 60, 10), _turn(200, 150, 20)])
    seen = _fake_codex(monkeypatch, stream)
    assert workers._codex('codex', 'm', 'q', '/tmp', 7) == (0, 'final', 330, 210)
    assert '--json' in seen[0] and '-o' in seen[0]


def test_codex_without_usage_or_answer(monkeypatch):
    _fake_codex(monkeypatch, 'plain log')
    assert workers._codex('codex', 'm', 'q', '/tmp', 7) == (0, 'final', 0, 0)
    _fake_codex(monkeypatch, _turn(10, 4, 1), answer='')
    code, text, tokens, cached = workers._codex('codex', 'm', 'q', '/tmp', 7)
    assert (code, tokens, cached) == (1, 11, 4) and text.endswith('without a Codex answer')


def test_codex_failure_keeps_the_json_reason_in_the_logged_tail(monkeypatch):
    failed = json.dumps({'type': 'turn.failed', 'error': {'message': CODEX_LIMIT}})
    _fake_codex(monkeypatch, f'{failed}\nnoise ' + 'x' * 300, answer='', code=1)
    code, text, tokens, cached = workers._codex('codex', 'm', 'q', '/tmp', 7)
    assert (code, tokens, cached) == (1, 0, 0) and CODEX_LIMIT in text[-160:]
    assert workers.classify(code, text) == 'quota'


@pytest.mark.parametrize('harness, expected', [('claude', (132, 100)), ('codex', (110, 60))])
def test_call_logs_real_tokens_that_worker_calls_reads(tmp_path, monkeypatch, harness, expected):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    monkeypatch.setattr(workers, 'find', lambda _: '/bin/fake')
    monkeypatch.setattr(workers, 'catalog', lambda: [{'worker': 'a', 'harness': harness, 'id': 'm'}])
    if harness == 'codex':
        _fake_codex(monkeypatch, _turn(100, 60, 10))
    else:
        monkeypatch.setattr(workers, 'run', lambda cmd, cwd=None, timeout=0: (0, _claude_json()))
    result = workers.call('a', 'safe prompt')
    assert (result.status, result.tokens, result.cached_tokens) == ('ok', *expected)
    row = log.read_text(encoding='utf-8').rstrip('\n').split('\t')
    assert len(row) == 10 and row[-2:] == [str(n) for n in expected]
    assert pool.worker_calls(tmp_path)[0]['actual_tok'] == str(expected[0])


@pytest.mark.parametrize('harness, events, peak', [
    ('claude', [
        {'type': 'assistant', 'message': {'usage': CLAUDE_USAGE}},
        {'type': 'assistant', 'parent_tool_use_id': 'nested', 'message': {'usage': {'input_tokens': 900}}},
        {'type': 'assistant', 'message': {'usage': {'input_tokens': 20, 'output_tokens': 400}}},
    ], 125),
    ('opencode', [
        {'type': 'step_finish', 'part': {'tokens': {'input': 15, 'cache': {'read': 10, 'write': 5}}}},
        {'type': 'step_finish', 'part': {'tokens': {'input': 10, 'output': 200}}},
        {'type': 'text', 'part': {'text': 'done'}},
    ], 30),
    ('codex', [], None),
])
def test_delegated_context_records_only_observed_input_peaks(tmp_path, monkeypatch, harness, events, peak):
    monkeypatch.setenv('WOS_SESSION_ID', 'peak-session')
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    monkeypatch.setattr(workers, 'find', lambda _: '/bin/fake')
    monkeypatch.setattr(workers, 'catalog', lambda: [{'worker': 'a', 'harness': harness, 'id': 'm'}])
    stream = '\n'.join(map(json.dumps, events))
    if harness == 'codex':
        _fake_codex(monkeypatch, _turn(1000, 800, 10))
    else:
        raw = stream + ('\n' + _claude_json() if harness == 'claude' else '')
        monkeypatch.setattr(workers, 'run', lambda cmd, **kwargs: (0, raw))
    assert workers.call('a', 'safe prompt').status == 'ok'
    assert workers.delegated_contexts('peak-session') == [peak]
    assert workers.delegated_contexts('other-session') == []


def test_claude_parses_json_with_unterminated_stderr_and_line_separator(monkeypatch):
    reply = json.dumps({'type': 'result', 'is_error': False, 'result': 'a\u2028b', 'usage': CLAUDE_USAGE}, ensure_ascii=False)
    assert _claude(monkeypatch, reply + 'warning on stderr')[0] == (0, 'a\u2028b', 132, 100)


def test_record_carriage_return_in_reason_keeps_one_readable_row(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, 'LOG', tmp_path / 'workers.tsv')
    workers.record(workers.Result('a', 'm', 'unknown', 'bad\rthing\r\nmore', 1.0, 132, 100))
    rows = pool.worker_calls(tmp_path)
    assert len(rows) == 1 and rows[0]['actual_tok'] == '132'


@pytest.mark.parametrize('tokens, expected', [(50, ['50', '0']), (0, ['-', '-'])])
def test_record_tells_measured_zero_cache_from_unmeasured(tmp_path, monkeypatch, tokens, expected):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    workers.record(workers.Result('a', 'm', 'ok', 'done', 1.0, tokens, 0))
    assert log.read_text(encoding='utf-8').rstrip('\n').split('\t')[-2:] == expected

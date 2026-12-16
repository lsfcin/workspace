# T0 worker catalog: models.txt, workers.txt, delegate/SPECS.md, wos/levels, and craft/routing.md agree on model routing, and quota misses cool down.
import datetime
import importlib.machinery
import importlib.util
import pathlib
import re
import sys

_TOOLS = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_TOOLS))
import workers  # noqa: E402

ROOT = workers.ROOT
DATE = re.compile(r'^(-|\d{4}-\d{2}(-\d{2})?)$')


def _levels():
    loader = importlib.machinery.SourceFileLoader('wos_levels', str(ROOT / 'core/tools/wos/levels'))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('wos_levels', loader))
    loader.exec_module(module)
    return module


def _ask():
    loader = importlib.machinery.SourceFileLoader('delegate_ask', str(ROOT / 'core/tools/delegate/ask'))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('delegate_ask', loader))
    loader.exec_module(module)
    return module


def unknown_models(worker_rows, model_rows):
    """Workers whose `model` has no row in models.txt."""
    known = {m['model'] for m in model_rows}
    return [w['worker'] for w in worker_rows if w['model'] not in known]


def test_every_row_has_exactly_the_header_columns():
    for path in (workers.CATALOG, workers.MODELS):
        lines = path.read_text(encoding='utf-8').splitlines()
        width = len(next(l for l in reversed(lines) if l.startswith('# ') and '\t' in l).split('\t'))
        bad = [l.split('\t')[0] for l in lines if l.strip() and not l.startswith('#') and len(l.split('\t')) != width]
        assert not bad, f'{path.name}: rows without {width} columns: {bad}'


def test_every_worker_names_a_model_models_txt_declares():
    assert unknown_models(workers.table(workers.CATALOG), workers.table(workers.MODELS)) == []


def test_a_worker_whose_model_row_is_gone_is_named():
    rows = workers.table(workers.MODELS)
    assert unknown_models(workers.table(workers.CATALOG), rows[1:]) == [
        w['worker'] for w in workers.table(workers.CATALOG) if w['model'] == rows[0]['model']]


def test_structured_columns_hold_what_they_claim():
    for m in workers.table(workers.MODELS):
        assert m['tools'] in ('tools', 'text'), m['model']
        assert all(re.fullmatch(r'-|\d+(\.\d+)?', m[k]) for k in ('intel', 'coding', 'agentic')), m['model']
        assert DATE.match(m['bench_date']), m['model']
    for w in workers.table(workers.CATALOG):
        assert w['chain'] == '-' or w['chain'].isdigit(), w['worker']
        assert DATE.match(w['depleted']) and DATE.match(w['date']), w['worker']


def test_every_worker_is_in_its_quota_pool():
    expected = {
        'agy-gemini-pro': {'neon'},
        'agy-gemini-flash': {'hydrogen'},
        'agy-3p': {'sonnet-agy'},
        'codex': {'codex', 'sol', 'terra', 'luna'},
        'claude-code': {'claude-high', 'claude-medium', 'claude-low'},
        'free': {'deepseek', 'nemotron', 'glm', 'nemotron-vl', 'local'},
    }
    rows = workers.catalog()
    assert len(rows) == 15
    assert {(row['worker'], row['pool']) for row in rows} == {
        (worker, pool) for pool, members in expected.items() for worker in members}


def test_a_host_harness_worker_runs_the_id_levels_gives_that_level():
    harnesses = _levels().HARNESSES
    for w in workers.table(workers.CATALOG):
        if w['harness'] in harnesses:
            assert w['id'] == harnesses[w['harness']][0][w['level']], w['worker']


def test_every_harness_has_its_call_in_agents_specs():
    labels = [l.split('|')[1].strip().lower() for l in
              (ROOT / 'core/tools/delegate/SPECS.md').read_text(encoding='utf-8').splitlines() if l.startswith('| ')]
    missing = {w['harness'] for w in workers.table(workers.CATALOG)} - {
        h for h in workers.PLACES if any(label.startswith(h) for label in labels)}
    assert not missing, f'core/tools/delegate/SPECS.md has no call row for {sorted(missing)}'


def test_craft_routing_points_at_models_txt_and_copies_no_benchmark():
    text = (ROOT / 'core/flows/craft/routing.md').read_text(encoding='utf-8')
    assert 'models.txt' in text and not re.search(r'^\|[^\n]*\bintel\b', text, re.M)


def test_a_quota_miss_leaves_the_chain_until_it_cools_or_an_answer_clears_it(tmp_path, monkeypatch):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    monkeypatch.setattr(workers.worker_guard, 'ACTIVE', tmp_path / 'active')
    first = workers.chain()[0]['worker']
    names = lambda now: [r['worker'] for r in workers.chain(now)]  # noqa: E731
    log.write_text(f'2026-01-01T12:00\t{first}\tm\t-\tquota\t1.0\tlimit\n', encoding='utf-8', newline='\n')
    assert first not in names('2026-01-01T12:30')
    assert first in names(f'2026-01-01T{12 + workers.COOLDOWNS_H[0]}:01')
    with log.open('a', encoding='utf-8', newline='\n') as fh:
        fh.write(f'2026-01-01T12:10\t{first}\tm\t-\tok\t1.0\t\n')
    assert first in names('2026-01-01T12:30')


def test_quota_misses_in_a_row_cool_longer_and_only_an_ok_ends_the_run(tmp_path, monkeypatch):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    line = lambda day, status: f'2026-01-{day:02d}T12:00\tw\tm\t-\t{status}\t1.0\t\n'  # noqa: E731

    def cooling_after(*rows, at):
        log.write_text(''.join(rows), encoding='utf-8', newline='\n')
        return workers.cooling('w', at) != ''

    assert cooling_after(line(1, 'quota'), at='2026-01-01T17:59')
    assert not cooling_after(line(1, 'quota'), at='2026-01-01T18:01')
    two = (line(1, 'quota'), line(2, 'timeout'), line(3, 'quota'))
    assert cooling_after(*two, at='2026-01-04T11:59')
    assert not cooling_after(*two, at='2026-01-04T12:01')
    four = (line(1, 'quota'), line(2, 'quota'), line(3, 'quota'), line(4, 'quota'))
    assert cooling_after(*four, at='2026-01-07T11:59')
    assert not cooling_after(*four, at='2026-01-07T12:01')
    reset = (line(1, 'quota'), line(2, 'quota'), line(3, 'ok'), line(4, 'quota'))
    assert not cooling_after(*reset, at='2026-01-04T18:01')


def test_tally_24h_accepts_legacy_and_offset_stamps_and_counts_only_the_window(tmp_path, monkeypatch):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    offset = datetime.datetime(2026, 12, 14, 10).astimezone(datetime.timezone.utc).isoformat()
    log.write_text(
        '2026-12-13T11:59\tw\tm\t-\tok\t80\n'
        '2026-12-13T12:00\tw\tm\t-\tok\t10\n'
        f'{offset}\tw\tm\t-\tok\t20\n'
        '2026-12-14T12:00\tw\tm\t-\ttimeout\t900\n'
        '2026-12-14T12:01\tw\tm\t-\tok\t70\n'
        'invalid\tw\tm\t-\tok\t90\n'
        '2026-12-13T11:59\told\tm\t-\tok\t7\n',
        encoding='utf-8',
        newline='\n',
    )
    assert workers.tally(24, now='2026-12-14T12:00') == {'w': (3, 2 / 3, 15)}
    assert workers.tally()['w'] == (6, 5 / 6, 70)
    assert workers.tally(24, now='2026-12-20T12:00') == {}


def test_effective_stats_switch_to_the_recent_window_at_thirty_calls(tmp_path, monkeypatch):
    log = tmp_path / 'workers.tsv'
    monkeypatch.setattr(workers, 'LOG', log)
    recent = '2026-12-14T10:00\tw\tm\t-\tok\t7\n'
    log.write_text('2026-12-10T10:00\tw\tm\t-\ttimeout\t900\n' + recent * 29, encoding='utf-8', newline='\n')
    now = datetime.datetime(2026, 12, 14, 12)
    assert workers.effective_stats('w', now=now) == (30, 29 / 30, 7)
    assert workers.effective_stats('missing', now=now) == (0, 0, 0)
    with log.open('a', encoding='utf-8', newline='\n') as fh:
        fh.write(recent)
    assert workers.effective_stats('w', now=now) == (30, 1, 7)


def test_roles_load_from_core_roles_and_exclude_non_roles():
    roles = _ask().ROLES
    expected_delegate = {'advocate', 'opponent', 'mediator', 'summarizer', 'critic', 'gatherer', 'quoter', 'coder', 'designer'}
    expected_domain = {'lead', 'montador', 'researcher', 'reviewer', 'verifier', 'writer'}
    assert expected_delegate | expected_domain <= set(roles)
    assert not ({'role-name', '_template', 'CONTEXT', 'SPECS'} & set(roles))
    for name, body in roles.items():
        assert body and body == body.strip() and not body.startswith('---'), name
    assert 'You write the code the task asks for' in roles['coder']


def test_load_roles_parses_frontmatter_and_falls_back_to_stem(tmp_path):
    (tmp_path / '_template.md').write_text('---\nname: role-name\n---\n\nIgnored\n', encoding='utf-8', newline='\n')
    (tmp_path / 'CONTEXT.md').write_text('# Context\nIgnored\n', encoding='utf-8', newline='\n')
    (tmp_path / 'SPECS.md').write_text('# Specs\nIgnored\n', encoding='utf-8', newline='\n')
    (tmp_path / 'alpha.md').write_text('---\nname: custom-alpha\nlevel: low\n---\n\n  Alpha body.  \n', encoding='utf-8', newline='\n')
    (tmp_path / 'beta.md').write_text('---\nlevel: medium\n---\n\nBeta body.\n', encoding='utf-8', newline='\n')
    (tmp_path / 'gamma.md').write_text('\nGamma body.\n', encoding='utf-8', newline='\n')
    assert _ask().delegation.load_roles(tmp_path) == {
        'custom-alpha': 'Alpha body.',
        'beta': 'Beta body.',
        'gamma': 'Gamma body.',
    }

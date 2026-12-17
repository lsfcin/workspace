# Quota-aware ranking, worker alias for pin, and auto-exclusion of 0%-ok workers in plan_route.
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'delegate'))

import plan_route  # noqa: E402

STEP = {'id': 's1', 'role': 'gatherer'}


def rows(*names):
    return [dict(worker=n, pool=f'p-{n}', level='medium', job='describe') for n in names]


def pools(**used):
    return {f'p-{n}': dict(pool=f'p-{n}', window='weekly', used_pct=u, reset_at='-', used_5h_pct='-')
            for n, u in used.items()}


def pick(step, cands, **kw):
    return plan_route.choose_ranked(step, (), cands, {}, Counter(), **kw)


def test_low_quota_outranks_hot_pool():
    for order in (('hot', 'cool'), ('cool', 'hot')):
        assert pick(STEP, rows(*order), pools=pools(hot=88.8, cool=12))[0]['worker'] == 'cool'


def test_worker_alias_pins():
    chosen = pick(dict(STEP, worker='hot'), rows('hot', 'cool'), pools=pools(hot=88.8, cool=12))[0]
    assert chosen['worker'] == 'hot'


def test_pin_wins_over_worker_alias():
    chosen = pick(dict(STEP, pin='cool', worker='hot'), rows('hot', 'cool'), pools=pools(hot=1, cool=90))[0]
    assert chosen['worker'] == 'cool'


def test_broken_worker_excluded_unless_pinned():
    stats = {'glm': (4, 0)}
    chosen, _, _, rejected = pick(STEP, rows('glm', 'ok'), stats=stats, pools=pools(glm=0, ok=50))
    assert chosen['worker'] == 'ok' and 'glm' in rejected
    assert pick(dict(STEP, pin='glm'), rows('glm', 'ok'), stats=stats)[0]['worker'] == 'glm'


def test_few_calls_not_broken():
    assert pick(STEP, rows('glm'), stats={'glm': (2, 0)})[0]['worker'] == 'glm'

# Tests single-responsibility write_paths cap (<=5 unless allow_multi_write) in plan.py and delegation.py.
from contextlib import nullcontext

import pytest

import delegation
import plan


CASES = [
    (4, {}, False),
    (5, {}, False),
    (6, {}, True),
    (6, {'allow_multi_write': False}, True),
    (6, {'allow_multi_write': 1}, True),
    (6, {'allow_multi_write': 'true'}, True),
    (6, {'allow_multi_write': True}, False),
]
LIMIT_MESSAGE = r'single-responsibility limit: 6 write_paths \(max 5\).*allow_multi_write: true'


@pytest.mark.parametrize('count, options, rejected', CASES)
def test_contract_write_path_limit(count, options, rejected):
    contract = {
        'goal': 'Update modules', 'role': 'coder', 'work': 'draft', 'return': 'artifact',
        'attempt': (1, 2), 'write_paths': [f'module{i}.py' for i in range(count)],
        'checks': ['pytest'], **options,
    }
    with pytest.raises(ValueError, match=LIMIT_MESSAGE) if rejected else nullcontext():
        delegation.validate(contract, works={'draft'}, roles={'coder'})


@pytest.mark.parametrize('count, options, rejected', CASES)
def test_worker_step_write_path_limit(tmp_path, count, options, rejected):
    step = {'id': 'update', 'kind': 'worker', 'write_paths': [f'module{i}.py' for i in range(count)], **options}
    with pytest.raises(ValueError, match=LIMIT_MESSAGE) if rejected else nullcontext():
        plan.graph({'steps': [step]}, tmp_path)


@pytest.mark.parametrize('kind', ['deterministic', 'human'])
def test_non_worker_step_has_no_single_responsibility_limit(tmp_path, kind):
    step = {'id': 'update', 'kind': kind, 'write_paths': [f'module{i}.py' for i in range(6)]}
    plan.graph({'steps': [step]}, tmp_path)

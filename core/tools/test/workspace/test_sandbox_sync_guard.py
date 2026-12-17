# Regression: PostToolUse routing sync leaves the worker's sibling CONTEXT.md untouched.
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import WORKSPACE_ROOT
import sandbox
from context_synchronizer import sync


HOOKS = WORKSPACE_ROOT / 'core/hooks'


@pytest.fixture
def wrapper_dir(tmp_path):
    directory = tmp_path / 'core/hooks/git'
    directory.mkdir(parents=True)
    (directory / 'git').touch(mode=0o755)
    return directory


@pytest.mark.parametrize('entry', ['absolute', 'relative', 'directory-link', 'executable-link'])
def test_real_git_skips_the_wrapper_on_path(tmp_path, monkeypatch, wrapper_dir, entry):
    native = tmp_path / 'native' / 'git'
    native.parent.mkdir()
    native.touch(mode=0o755)
    monkeypatch.chdir(tmp_path)
    link = tmp_path / 'bin'
    if entry == 'directory-link':
        link.symlink_to(wrapper_dir, target_is_directory=True)
    elif entry == 'executable-link':
        link.mkdir()
        (link / 'git').symlink_to(wrapper_dir / 'git')
    wrapper_entry = {'absolute': wrapper_dir, 'relative': Path('core/hooks/git')}.get(entry, link)
    monkeypatch.setenv('PATH', f'{wrapper_entry}{os.pathsep}{native.parent}')

    assert Path(sandbox._real_git()).samefile(native)


def test_real_git_does_not_fall_back_to_the_wrapper(monkeypatch, wrapper_dir):
    monkeypatch.setenv('PATH', str(wrapper_dir))
    with pytest.raises(FileNotFoundError, match='real git not found'):
        sandbox._real_git()


@pytest.fixture
def sibling_context(tmp_path):
    context = tmp_path / 'CONTEXT.md'
    context.write_text('# Example\n> Directory notes\n', encoding='utf-8', newline='\n')
    return context


@pytest.fixture(params=[None, '0', '1'], ids=['unset', 'zero', 'one'])
def sandboxed(request, monkeypatch):
    monkeypatch.delenv('WOS_FEATURES_OFF', raising=False)
    if request.param is None:
        monkeypatch.delenv('WOS_SANDBOX', raising=False)
    else:
        monkeypatch.setenv('WOS_SANDBOX', request.param)
    return request.param == '1'


def assert_routing(context, before, source, sandboxed):
    after = context.read_bytes()
    if sandboxed:
        assert after == before
    else:
        assert after.startswith(before)
        assert b'<!-- routing:start -->' in after
        assert f'| `{source.name}` |'.encode('utf-8') in after


@pytest.mark.parametrize('entrypoint', ['cli', 'library'])
def test_context_synchronizer_respects_sandbox(tmp_path, sibling_context, sandboxed, entrypoint):
    before = sibling_context.read_bytes()
    source = tmp_path / 'new_file.py'
    source.write_text('# Newly created source file.\n', encoding='utf-8', newline='\n')
    if entrypoint == 'cli':
        subprocess.run(
            [sys.executable, HOOKS / 'routing/context_synchronizer.py', source],
            cwd=tmp_path, check=True, capture_output=True,
        )
    else:
        sync(source)
    assert_routing(sibling_context, before, source, sandboxed)


def test_post_edit_respects_sandbox(tmp_path, sibling_context, sandboxed, monkeypatch):
    before = sibling_context.read_bytes()
    source = tmp_path / 'main.tex'
    content = '% Newly created paper.\n\\section{Example}\\label{sec:example}\n'
    source.write_text(content, encoding='utf-8', newline='\n')
    payload = json.dumps({
        'tool_name': 'Write',
        'tool_input': {'file_path': str(source), 'content': content},
    })
    monkeypatch.setenv('CLAUDE_TOOL_INPUT', payload)
    monkeypatch.setenv('CLAUDE_TOOL_NAME', 'Write')
    result = subprocess.run(
        ['bash', '-x', HOOKS / 'post-edit.sh'], cwd=tmp_path, check=True,
        capture_output=True, text=True, encoding='utf-8',
    )

    assert '/postedit/sync.sh' in result.stderr
    assert '/postedit/lint.sh' in result.stderr
    assert_routing(sibling_context, before, source, sandboxed)
    labels = tmp_path / 'labels.md'
    if sandboxed:
        # Calling the routing CLI would also leave CONTEXT.md unchanged.
        assert 'hooks/routing/context_synchronizer.py' not in result.stderr
        assert not labels.exists()
    else:
        assert 'sec:example' in labels.read_text(encoding='utf-8')

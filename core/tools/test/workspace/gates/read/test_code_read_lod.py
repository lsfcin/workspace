# T0: 3-level code LOD footer, AST stale/absent fallback, PostToolUse guard, scoreboard, and prune.
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from conftest import WORKSPACE_ROOT
from platform_law import interpreter

sys.path.insert(0, str(WORKSPACE_ROOT / 'core/hooks/read'))
sys.path.insert(0, str(WORKSPACE_ROOT / 'core/hooks/session'))
import code_lod  # noqa: E402

DISPATCH = WORKSPACE_ROOT / 'core/hooks/dispatch.py'
PRE_READ = 'hooks/read/pre-read.py'
MD_GATE = 'hooks/read/md-read-lod.py'
CTX_GATE = 'hooks/read/context-gate.py'
TRACKER = 'hooks/read/context-tracker.py'
PRUNE = 'hooks/session/session-prune.py'


def _sid(prefix: str = 'clod') -> str:
    return f'{prefix}-{uuid.uuid4().hex[:10]}'


def _run(rel: str, payload: dict, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ['sh', str(WORKSPACE_ROOT / 'core/run'), rel],
        input=json.dumps(payload), capture_output=True, text=True,
        check=False, encoding='utf-8', env=env,
    )


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {
        **os.environ,
        'WOS_SESSION_STATE': str(tmp_path / 'state'),
        'WOS_LOD_LOG': str(tmp_path / 'lod-events.tsv'),
        'WOS_SCOREBOARD': str(tmp_path / 'scoreboard.tsv'),
        **extra,
    }


def test_three_level_python_flow_footer_and_telemetry(tmp_path: Path) -> None:
    env = _env(tmp_path)
    sid = _sid('3lvl')
    src = tmp_path / 'sample.py'
    src.write_text(
        '"""Module summary."""\nLIMIT = 42\n\ndef compute(x: int) -> int:\n    """Double value."""\n    return x * 2\n',
        encoding='utf-8', newline='\n',
    )
    stub = tmp_path / 'sample.pyi'
    stub.write_text('LIMIT: int\ndef compute(x: int) -> int: ...\n', encoding='utf-8', newline='\n')

    r1 = _run(PRE_READ, {'session_id': sid, 'tool_input': {'file_path': str(src)}}, env)
    assert r1.returncode == 0
    iface_fp = Path(json.loads(r1.stdout)['hookSpecificOutput']['updatedInput']['file_path'])
    iface_lines = iface_fp.read_text(encoding='utf-8').splitlines()
    assert iface_lines[0].startswith('LIMIT: int')
    assert iface_lines[-2].startswith('# LOD: interface of ')
    assert '.summary.py' in iface_lines[-1]

    summary_fp = next(iface_fp.parent.glob('*-sample.summary.py'))
    assert _run(CTX_GATE, {'session_id': sid, 'tool_input': {'file_path': str(summary_fp)}}, env).returncode == 0
    assert _run(PRE_READ, {'session_id': sid, 'tool_input': {'file_path': str(summary_fp)}}, env).returncode == 0
    sum_text = summary_fp.read_text(encoding='utf-8')
    assert 'LIMIT = 42' in sum_text and '# L4-6' in sum_text and 'Double value.' in sum_text
    assert sum_text.splitlines()[-2].startswith('# LOD: summary of ')

    assert _run(PRE_READ, {'session_id': sid, 'tool_input': {'file_path': str(src), 'offset': 4, 'limit': 3}}, env).returncode == 0
    assert _run(PRE_READ, {'session_id': sid, 'tool_input': {'file_path': str(src)}}, env).returncode == 0

    levels = [row.split('\t')[3] for row in (tmp_path / 'lod-events.tsv').read_text(encoding='utf-8').splitlines()]
    assert levels == ['interface', 'summary', 'slice', 'full']


def test_python_absent_and_stale_stubs_use_ast_without_touching_repo(tmp_path: Path) -> None:
    env = _env(tmp_path)
    src = tmp_path / 'mod.py'
    src.write_text('def alpha(n: int) -> int:\n    return n + 1\n', encoding='utf-8', newline='\n')

    r_abs = _run(PRE_READ, {'session_id': _sid('abs'), 'tool_input': {'file_path': str(src)}}, env)
    hso_abs = json.loads(r_abs.stdout)['hookSpecificOutput']
    assert 'NO INTERFACE' not in hso_abs['additionalContext']
    assert 'LOD: interface (AST)' in hso_abs['additionalContext']
    assert 'def alpha(n: int) -> int: ...' in Path(hso_abs['updatedInput']['file_path']).read_text(encoding='utf-8')
    assert not (tmp_path / 'mod.pyi').exists()

    stub = tmp_path / 'mod.pyi'
    stub.write_text('def old() -> None: ...\n', encoding='utf-8', newline='\n')
    os.utime(stub, (0, 0))
    r_stl = _run(PRE_READ, {'session_id': _sid('stl'), 'tool_input': {'file_path': str(src)}}, env)
    hso_stl = json.loads(r_stl.stdout)['hookSpecificOutput']
    assert 'INTERFACE STALE' in hso_stl['additionalContext']
    assert 'def alpha(n: int) -> int: ...' in Path(hso_stl['updatedInput']['file_path']).read_text(encoding='utf-8')
    assert stub.read_text(encoding='utf-8') == 'def old() -> None: ...\n'


def test_post_tool_tracker_skips_rewritten_specs_until_full_read(tmp_path: Path) -> None:
    env = _env(tmp_path)
    sid = _sid('spec')
    spec = tmp_path / 'SPECS.md'
    spec.write_text('# Spec\n' + '\n'.join(f'## Sec {i}\nBody {i}.' for i in range(90)),
                    encoding='utf-8', newline='\n')

    r1 = _run(MD_GATE, {'session_id': sid, 'tool_input': {'file_path': str(spec)}}, env)
    lod_fp = json.loads(r1.stdout)['hookSpecificOutput']['updatedInput']['file_path']
    # Harness returning either rewritten path or original path must NOT mark SPECS.md seen on 1st read.
    _run(TRACKER, {'session_id': sid, 'tool_name': 'Read', 'tool_input': {'file_path': lod_fp}}, env)
    _run(TRACKER, {'session_id': sid, 'tool_name': 'Read', 'tool_input': {'file_path': str(spec)}}, env)
    ctx_dir = tmp_path / 'state' / f'claude_ctx_seen_{sid}'
    assert not ctx_dir.exists() or not any(ctx_dir.iterdir())

    # 2nd unbounded read allows full file and clears pending guard, so PostToolUse marks SPECS.md.
    r2 = _run(MD_GATE, {'session_id': sid, 'tool_input': {'file_path': str(spec)}}, env)
    assert (r2.returncode, r2.stdout) == (0, '')
    _run(TRACKER, {'session_id': sid, 'tool_name': 'Read', 'tool_input': {'file_path': str(spec)}}, env)
    assert any(ctx_dir.iterdir())


def test_dispatch_records_found_on_rewrite_and_prune_cleans_lod(tmp_path: Path, monkeypatch) -> None:
    env = _env(tmp_path)
    src = tmp_path / 'app.py'
    src.write_text('def run() -> None:\n    pass\n', encoding='utf-8', newline='\n')
    (tmp_path / 'app.pyi').write_text('def run() -> None: ...\n', encoding='utf-8', newline='\n')
    doc = tmp_path / 'long.md'
    doc.write_text('# Doc\n' + '\n'.join(f'## S{i}\nLine {i}.' for i in range(90)),
                   encoding='utf-8', newline='\n')

    for p in (src, doc):
        res = subprocess.run(
            [interpreter(), str(DISPATCH)],
            input=json.dumps({'session_id': _sid('sb'), 'cwd': str(tmp_path),
                              'tool_name': 'Read', 'tool_input': {'file_path': str(p)}}),
            capture_output=True, text=True, cwd=str(WORKSPACE_ROOT), env=env, encoding='utf-8',
        )
        assert res.returncode == 0
    sb = (tmp_path / 'scoreboard.tsv').read_text(encoding='utf-8')
    assert 'interface-first-reads\tfound' in sb
    assert 'md-surgical-reads\tfound' in sb

    # Session prune drops claude_md_lod_seen_*, claude_lod_pending_*, and old files inside wos-lod/.
    state = tmp_path / 'state'
    lod = state / 'tmp' / 'wos-lod'
    lod.mkdir(parents=True, exist_ok=True)
    old_lod = lod / 'old.md'
    new_lod = lod / 'new.md'
    old_lod.write_text('old', encoding='utf-8', newline='\n')
    new_lod.write_text('new', encoding='utf-8', newline='\n')
    old_seen = state / 'claude_md_lod_seen_old'
    old_pend = state / 'claude_lod_pending_old'
    old_seen.mkdir(parents=True, exist_ok=True)
    old_pend.mkdir(parents=True, exist_ok=True)
    for item in (old_lod, old_seen, old_pend):
        os.utime(item, (0, 0))
    monkeypatch.setenv('WOS_SESSION_STATE', str(state))
    assert _run(PRUNE, {}, {**env, 'WOS_SESSION_STATE': str(state)}).returncode == 0
    assert not old_lod.exists() and new_lod.exists()
    assert not old_seen.exists() and not old_pend.exists()

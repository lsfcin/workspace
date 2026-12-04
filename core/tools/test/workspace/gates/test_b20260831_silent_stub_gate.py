# b20260831-silent-stub-gate regression — a gate that is OFF must say so.
#
# core/hooks/read/pre-read.py ranked its three states backwards, back when it was shell. A CURRENT
# stub hard-blocked the
# read, a STALE one warned and allowed, and a MISSING one hit `[ ! -f "$iface" ] && exit 0` and
# said nothing at all -- so the worst state was the quietest, and the hook read as passing while
# the interface-first discipline was switched off for that file. entropy_size.stub_signals knew
# ("a missing one does not break -- it silently switches the discipline off, and nothing said so")
# and counted 200 of them into nested ISSUES.md files that B5 says no clone has ever had.
#
# The fix allows the read -- blocking a reader because a GENERATOR never ran punishes the wrong
# side -- and never in silence. This spec holds all four states, because the guarantee is the
# ranking, not any one branch.
import json
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

from conftest import WORKSPACE_ROOT

GATE = 'hooks/read/pre-read.py'

sys.path.insert(0, str(WORKSPACE_ROOT / 'core/hooks/stubgen'))
sys.path.insert(0, str(WORKSPACE_ROOT / 'core/hooks/commit'))
sys.path.insert(0, str(WORKSPACE_ROOT / 'core/hooks/entropy'))
from entropy_size import stub_signals  # noqa: E402
from generators import _sweep  # noqa: E402
from stubs import interface_for  # noqa: E402


def _session(name: str) -> str:
    """A session no earlier run has used. The gate's markers live in core/state and outlive a reboot;
    tmp_path lives in /tmp and does not, so after one the pytest-N paths repeat and a fixed session
    finds this file already announced — the first suite run after a boot failed, the next ones passed."""
    return f'{name}-{uuid.uuid4().hex[:12]}'


def _read(path, session: str) -> subprocess.CompletedProcess:
    """The hook as the Read protocol delivers it: payload on stdin, verdict in the exit code."""
    payload = json.dumps({'session_id': session, 'tool_input': {'file_path': str(path)}})
    return subprocess.run(['sh', str(WORKSPACE_ROOT / 'core/run'), GATE], input=payload,
                          capture_output=True, text=True, check=False,
                          encoding='utf-8', errors='replace')


def test_a_missing_stub_is_announced_and_the_read_is_allowed(tmp_path):
    source = tmp_path / 'nostub.ts'
    source.write_text('export const f = (x: number): number => x;\n', encoding='utf-8', newline='\n')

    result = _read(source, _session('missing-stub'))

    assert result.returncode == 0, 'a missing stub must not block the reader'
    assert 'NO INTERFACE' in result.stdout, (
        f'the gate was OFF for {source.name} and said nothing:\n{result.stdout!r}')
    assert 'stubs.py' in result.stdout, 'the message must name the command that fixes it'

    py_src = tmp_path / 'nostub.py'
    py_src.write_text('def f(x):\n    return x\n', encoding='utf-8', newline='\n')
    py_res = _read(py_src, _session('py-ast'))
    assert py_res.returncode == 0
    assert 'NO INTERFACE' not in py_res.stdout


def test_the_announcement_is_made_once_per_file_per_session(tmp_path):
    """A loop over one file says this once — the codegraph reminder's rule, for the same reason."""
    source = tmp_path / 'nostub.ts'
    source.write_text('export const f = (x: number): number => x;\n', encoding='utf-8', newline='\n')

    session = _session('dedup-session')
    _read(source, session)
    again = _read(source, session)

    assert again.stdout == '', f'the reminder repeated within one session:\n{again.stdout!r}'


def test_an_empty_stub_counts_as_absent(tmp_path):
    """tsc writes a zero-byte .d.ts for a .js that exports nothing.

    Blocking on it would hand the reader a blank file instead of the source — so backfilling
    code/montagrade/partials/*.js would have zeroed three findings and broken the reading of three files.
    """
    source = tmp_path / 'partial.js'
    source.write_text('MODALS.edit = `<dialog></dialog>`;\n', encoding='utf-8', newline='\n')
    (tmp_path / 'partial.d.ts').write_text('', encoding='utf-8', newline='\n')

    result = _read(source, _session('empty-stub'))

    assert result.returncode == 0, 'an empty stub must never block a source read'
    assert 'NO INTERFACE' in result.stdout, 'an empty stub is absent, and absence must speak'


def test_a_type_with_no_interface_convention_stays_silent(tmp_path):
    """The other arm of the split line: no convention is not the same as a missing stub."""
    prose = tmp_path / 'notes.md'
    prose.write_text('# notes\n', encoding='utf-8', newline='\n')

    result = _read(prose, _session('no-convention'))

    assert result.returncode == 0
    assert result.stdout == '', f'a .md has no interface to miss:\n{result.stdout!r}'


def test_a_present_stub_rewrites_and_fallback_blocks(tmp_path, monkeypatch):
    """Current stub transparently rewrites to .pyi; WOS_NO_READ_REWRITE=1 blocks on exit 2."""
    source = tmp_path / 'stubbed.py'
    source.write_text('def f(x):\n    return x\n', encoding='utf-8', newline='\n')
    stub = tmp_path / 'stubbed.pyi'
    stub.write_text('def f(x): ...\n', encoding='utf-8', newline='\n')

    session = _session('present-stub')
    result = _read(source, session)
    assert result.returncode == 0, f'expected transparent rewrite on current stub:\n{result.stderr}'
    rewritten = Path(json.loads(result.stdout)['hookSpecificOutput']['updatedInput']['file_path'])
    assert rewritten.parent.name == 'wos-lod' and 'def f(x): ...' in rewritten.read_text(encoding='utf-8')
    assert _read(source, session).returncode == 0

    monkeypatch.setenv('WOS_NO_READ_REWRITE', '1')
    blocked = _read(source, _session('present-stub-fallback'))
    assert blocked.returncode == 2, 'WOS_NO_READ_REWRITE=1 must still block on a current stub'
    assert 'READ INTERFACE FIRST' in blocked.stderr


def test_the_interface_map_answers_for_javascript(tmp_path):
    """M2's premise: .js/.ts emit local .d.ts caches; .py uses on-the-fly AST (no disk stub)."""
    assert interface_for(tmp_path / 'a.js').name == 'a.d.ts'
    assert interface_for(tmp_path / 'a.ts').name == 'a.d.ts'
    assert interface_for(tmp_path / 'a.py') is None
    assert interface_for(tmp_path / 'a.md') is None


def test_the_commit_sweep_reaches_a_stubless_javascript_sibling(tmp_path):
    """The sweep was .py only, so a directory of .js could never be reached by staging one of them.

    The three negatives matter as much as the positive: a sibling that already has its .d.ts is
    not re-swept, and a minified or config file is not a source anyone stubs.
    """
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    for name, body in [('touched.js', 'export const a=1;\n'), ('orphan.js', 'export const b=2;\n'),
                       ('vendor.min.js', 'var x=1;\n'), ('stubbed.js', 'export const c=3;\n')]:
        (pkg / name).write_text(body, encoding='utf-8', newline='\n')
    (pkg / 'stubbed.d.ts').write_text('export declare const c: number;\n', encoding='utf-8', newline='\n')

    swept = _sweep(SimpleNamespace(toplevel=tmp_path), ['pkg/touched.js'], '*.js',
                   exclude=('.min.js', '.config.js'))

    assert swept == ['pkg/orphan.js', 'pkg/touched.js'], (
        f'the sweep must reach the stubless .js beside a staged one, and nothing else: {swept}')


def test_the_counter_names_the_interface_the_source_actually_wants(tmp_path):
    """The check behind all 200 findings had no test of its own until this one.

    The label is the trap: Path('a.d.ts').suffix is '.ts', so deriving the name from the interface
    path reports a .ts source as wanting '.ts'. It is read by whoever is about to fix the finding.
    """
    (tmp_path / 'a.ts').write_text('export const a = 1;\n', encoding='utf-8', newline='\n')
    (tmp_path / 'b.js').write_text('export const f = () => 1;\n', encoding='utf-8', newline='\n')
    (tmp_path / 'c.ts').write_text('export const g = () => 2;\n', encoding='utf-8', newline='\n')
    (tmp_path / 'c.d.ts').write_text('export declare const g: () => number;\n', encoding='utf-8', newline='\n')

    signals = stub_signals([tmp_path / 'a.ts', tmp_path / 'b.js', tmp_path / 'c.ts'])

    assert [s.rsplit('—', 1)[1].strip() for s in signals] == ['no .d.ts', 'no .d.ts']
    assert not any('c.ts' in s for s in signals), 'a stubbed source is not a finding'


def test_a_facade_is_not_a_finding(tmp_path):
    """The counter and the gate must agree on what a facade is.

    pre-read.py exempts them ("already minimal interfaces") and code/CONTEXT.md tells agents to
    read them — so 41 of the 200 findings asked for a stub the gate would never consult.
    """
    for name in ('__init__.py', 'index.ts'):
        (tmp_path / name).write_text('', encoding='utf-8', newline='\n')

    assert stub_signals([tmp_path / '__init__.py', tmp_path / 'index.ts']) == []

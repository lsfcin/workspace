"""Isolated git copies for worker edits and checks."""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager

_ACTIVE = set()
_GIT_LOCAL = ('GIT_DIR', 'GIT_INDEX_FILE', 'GIT_WORK_TREE', 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_PREFIX', 'GIT_COMMON_DIR')
CHECK_TIMEOUT, TAIL = 600, 1200  # check timeout (s) and failed-check tail (chars)
APPLIED, MARKER = 'delegate-applied', 'wos-sandbox'  # git-dir files: brought-back log & copy marker
EXTRA_BYTES, EXTRA_FILES = 25 * 1024 * 1024, 500
_CACHES = {'.venv', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.coverage'}
_SKIP = _CACHES | {'.git'}
_GIT = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false', '-c', 'user.name=delegate', '-c', 'user.email=delegate@localhost', '-c', 'core.quotePath=false']

def _real_git() -> str:
    """Find Git past wrapper directories and installed links to their executable."""
    wrapper_dir = ('core', 'hooks', 'git')
    for entry in filter(None, os.get_exec_path()):
        try:
            folder = pathlib.Path(entry).resolve()
            if folder.parts[-3:] == wrapper_dir:
                continue
            found = shutil.which(str(folder / 'git'))
            if found and pathlib.Path(found).resolve().parent.parts[-3:] != wrapper_dir:
                return found
        except (OSError, RuntimeError):
            continue  # An unresolvable PATH entry cannot supply Git.
    raise FileNotFoundError('real git not found on PATH')

def _git_wrapper_dir(copy: pathlib.Path | None = None) -> pathlib.Path | None:
    bases = (copy, pathlib.Path(__file__).resolve().parents[3])
    return next((b / 'core' / 'hooks' / 'git' for b in bases if b and (b / 'core' / 'hooks' / 'git' / 'git').is_file()), None)

def environment(copy: pathlib.Path | None = None):
    env = {**{k: v for k, v in os.environ.items() if k not in _GIT_LOCAL}, 'WOS_SANDBOX': '1'}
    if copy is not None and (git_dir := _git_wrapper_dir(copy)):
        env['PATH'] = f"{git_dir}{os.pathsep}{env['PATH']}" if env.get('PATH') else str(git_dir)
    return env

@contextmanager
def worker_env(copy: pathlib.Path | None = None):
    keys = (*_GIT_LOCAL, 'WOS_SANDBOX', 'PATH')
    saved = {k: os.environ.pop(k) for k in keys if k in os.environ}
    os.environ['WOS_SANDBOX'] = '1'
    path = saved.get('PATH', '')
    if git_dir := _git_wrapper_dir(copy):
        os.environ['PATH'] = f'{git_dir}{os.pathsep}{path}' if path else str(git_dir)
    elif path:
        os.environ['PATH'] = path
    try:
        yield
    finally:
        for key in keys:
            os.environ.pop(key, None)
        os.environ.update(saved)

def _git(copy: pathlib.Path, *args: str) -> str:
    return subprocess.run([_real_git(), *_GIT[1:], '-C', str(copy), *args], check=True, capture_output=True, env=environment(), text=True, encoding="utf-8").stdout

def owner(root: pathlib.Path, write_paths: list) -> tuple[pathlib.Path, str]:
    """Owning repo and its path prefix, including for nested repos."""
    repos = set()
    for w in write_paths:
        p = root / w
        while not p.exists():
            p = p.parent
        top = _git(p if p.is_dir() else p.parent, 'rev-parse', '--show-toplevel').strip()
        repos.add(pathlib.Path(top).resolve())
    if len(repos) != 1:
        raise ValueError(f'write_paths span {len(repos)} repos; one contract writes in one: {sorted(map(str, repos))}')
    repo = repos.pop()
    rel = repo.relative_to(root.resolve()).as_posix()
    return repo, '' if rel == '.' else rel + '/'

def _extra(root: pathlib.Path, copy: pathlib.Path, extra) -> list[str]:
    """Copy the declared files git left out (ignored paths, nested repos), capped; return what was copied."""
    done, size = [], 0
    for top in map(os.path.normpath, extra):
        if os.path.isabs(top) or pathlib.Path(top).parts[:1] == ('..',):
            continue
        for src in [root / top, *(root / top).rglob('*')]:
            rel = src.relative_to(root)
            if _SKIP & set(rel.parts) or not src.is_file() or (copy / rel).exists() or any((copy / q).is_symlink() for q in rel.parents):
                continue
            done, size = [*done, rel.as_posix()], size + src.stat().st_size
            if len(done) > EXTRA_FILES or size > EXTRA_BYTES:
                drop(copy)
                raise ValueError(f'contract: declared ignored paths exceed {EXTRA_BYTES >> 20} MB / {EXTRA_FILES} files at {rel}; name narrower paths')
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, copy / rel)
    return done

def make(root: pathlib.Path, extra=()) -> pathlib.Path:
    """Copy tracked edits, unignored new files and the declared `extra` paths, link the interpreter and commit the base."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / 'hooks'))
    from platform_law import scratch_root  # noqa: PLC0415 — a tree on tmpfs is RAM (Errno 122)
    copy = pathlib.Path(tempfile.mkdtemp(prefix='delegate-', dir=scratch_root(tree=True)))
    _ACTIVE.add(copy)
    tree = _git(root, 'stash', 'create').strip() or 'HEAD'
    archive = subprocess.run([_real_git(), '-C', str(root), 'archive', tree], check=True, capture_output=True, env=environment()).stdout
    subprocess.run(['tar', '-x', '-C', str(copy)], input=archive, check=True)
    new = _git(root, 'ls-files', '-z', '--others', '--exclude-standard').split('\0')
    for p in filter(None, new):
        if (root / p).is_file():
            (copy / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / p, copy / p)
    if (root / '.venv').exists():
        (copy / '.venv').symlink_to(root / '.venv')
    declared = _extra(root, copy, extra)
    _git(copy, 'init', '-q')
    (copy / '.git' / MARKER).write_text('', encoding='utf-8', newline='\n')
    _git(copy, 'add', '-A')
    archived = [p for p in _git(root, 'ls-tree', '-r', '-z', '--name-only', tree).split('\0') if p and (copy / p).exists()]
    if forced := archived + declared:
        subprocess.run([_real_git(), *_GIT[1:], '--literal-pathspecs', '-C', str(copy), 'add', '-f', '--pathspec-from-file=-', '--pathspec-file-nul'], input='\0'.join(forced), check=True, env=environment(), text=True, encoding='utf-8')
    _git(copy, 'commit', '-q', '-m', 'base')
    return copy

def _sig(data: bytes | None) -> str:
    return hashlib.sha256(data).hexdigest() if data is not None else 'missing'
def _disk(root: pathlib.Path, p: str) -> str:
    return _sig((root / p).read_bytes()) if (root / p).is_file() else 'missing'
def _applied(root: pathlib.Path) -> pathlib.Path:
    return root / _git(root, 'rev-parse', '--git-path', APPLIED).strip()

def snapshot(root: pathlib.Path, *, file_state: bool = False) -> dict[str, str]:
    """Hash dirty and untracked paths, with HEAD under ''. A copy audit includes modes and symlink targets."""
    head = subprocess.run([_real_git(), *_GIT[1:], '-C', str(root), 'rev-parse', '-q', '--verify', 'HEAD'], capture_output=True, env=environment(), text=True, encoding='utf-8')
    seen = {'': head.stdout.strip()}
    for p in changed(root):
        seen[p] = _disk(root, p)
        if file_state:
            path = root / p
            try:
                mode = path.lstat().st_mode
            except (FileNotFoundError, NotADirectoryError):
                continue
            seen[p] += f":{mode:o}:{path.readlink() if path.is_symlink() else ''}"
    return seen

def escaped(root: pathlib.Path, before: dict[str, str]) -> list[str]:
    """Content changes in the real tree, excluding files published by concurrent delegates."""
    head = before.get('', '')
    applied = set(_applied(root).read_text(encoding='utf-8').splitlines()) if _applied(root).is_file() else set()
    out = []
    for p in sorted((before.keys() | snapshot(root).keys()) - {''}):
        # A critic snapshot also carries file metadata. The applied log and HEAD compare content.
        was = before[p].partition(':')[0] if p in before else _start(root, head, p)
        now = _disk(root, p)
        if was != now and f'{now}\t{p}' not in applied:
            out.append(p)
    return out

def _start(root: pathlib.Path, head: str, p: str) -> str:
    """The content hash of a path that was clean at the start: its blob in that HEAD, or missing."""
    if not head:
        return 'missing'
    r = subprocess.run([_real_git(), *_GIT[1:], '-C', str(root), 'show', f'{head}:{p}'], capture_output=True, env=environment())
    return _sig(r.stdout) if r.returncode == 0 else 'missing'

def changed(copy: pathlib.Path, *scope: str) -> list[str]:
    """Every path the worker modified, created or deleted, relative to the copy; ignored ones only in a marked copy."""
    ignored = ['--ignored'] if (copy / '.git' / MARKER).exists() else []
    status = _git(copy, '--no-optional-locks', 'status', '--porcelain', '-z', '-uall', '--no-renames', *ignored, *scope)
    return sorted({e[3:] for e in status.split('\0') if e and not (e.startswith('!!') and (_CACHES & set(e[3:].split('/')) or e.endswith('.pyc')))})

def diff(copy: pathlib.Path, paths: list[str] | None = None, limit: int = 12000) -> str:
    """A diff against the base. The manifest and truncation notice take priority over the size limit."""
    scope = ('--', *paths) if paths is not None else ()
    files = changed(copy, *scope) if paths != [] else []
    if not files:
        return ''
    manifest = f'Changed files ({len(files)}): {json.dumps(files, ensure_ascii=False)}\n'
    new = set(_git(copy, 'ls-files', '-z', '--others', *scope).split('\0'))  # ignored ones are new files too
    patches = {}
    for p in files:
        f = copy / p
        if p in new and (f.is_symlink() or f.is_file()):
            content = str(f.readlink()) if f.is_symlink() else f.read_text(encoding='utf-8', errors='replace')
            patches[p] = f'--- /dev/null\n+++ b/{p}\n' + ''.join(f'+{line}\n' for line in content.splitlines())
        else:
            patches[p] = _git(copy, '--no-optional-locks', '--literal-pathspecs', 'diff', '--no-renames', '--no-color', '--no-ext-diff', '--no-textconv', 'HEAD', '--', p)
    if len(manifest) + sum(map(len, patches.values())) <= limit:
        return manifest + ''.join(patches.values())
    mark = '\n[… diff truncated. Incomplete or omitted patches: {}]\n'
    remaining = limit - len(manifest) - len(mark.format(json.dumps(files, ensure_ascii=False)))
    truncated = []
    # Fit small patches first so a large file cannot consume the budget for the rest.
    for index, p in enumerate(sorted(files, key=lambda p: len(patches[p]))):
        size = max(0, remaining) // (len(files) - index)
        if len(patches[p]) > size:
            truncated.append(p)
            head, newline, _ = patches[p][:size].rpartition('\n')
            patches[p] = head + newline
        remaining -= len(patches[p])
    return manifest + ''.join(patches.values()) + mark.format(json.dumps(sorted(truncated), ensure_ascii=False))

def check(copy: pathlib.Path, checks: list) -> list[tuple]:
    """(command, exit code, output tail) per check, run in the copy by the wrapper, never the worker."""
    def ignored() -> set:
        return set(_git(copy, 'ls-files', '-z', '--others', '--ignored', '--exclude-standard').split('\0')) if (copy / '.git' / MARKER).exists() else set()

    results, before = [], ignored()
    for cmd in checks:
        try:
            p = subprocess.run(cmd, shell=True, cwd=copy, env=environment(copy), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=CHECK_TIMEOUT)
            results.append((cmd, p.returncode, (p.stdout + p.stderr)[-TAIL:]))
        except subprocess.TimeoutExpired:
            results.append((cmd, 124, f'timed out after {CHECK_TIMEOUT} s'))
    for f in [copy / p for p in ignored() - before if (copy / p).is_file()]:
        f.unlink()  # what a check itself generates is not the worker's change on a retry
    return results

def bring(copy: pathlib.Path, root: pathlib.Path, paths: list) -> list[tuple]:
    done = []
    for p in paths:
        src, dst = copy / p, root / p
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            done.append((p, hashlib.sha256(src.read_bytes()).hexdigest()[:12]))
        else:
            dst.unlink(missing_ok=True)
            done.append((p, 'deleted'))
    with _applied(root).open('a', encoding='utf-8', newline='\n') as fh:
        fh.writelines(f'{_disk(root, p)}\t{p}\n' for p, _ in done)
    return done

def keep(copy: pathlib.Path) -> None:
    _ACTIVE.discard(copy)
def drop(copy: pathlib.Path) -> None:
    shutil.rmtree(copy, ignore_errors=True)
    if not copy.exists():
        keep(copy)

@atexit.register
def cleanup() -> None:
    for copy in tuple(_ACTIVE):
        drop(copy)

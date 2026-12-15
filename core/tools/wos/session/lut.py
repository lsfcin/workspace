# Build and query the workspace lookup tables.
import argparse
import ast
import os
import re
import subprocess
import sys
import tempfile
import tokenize
from itertools import islice
from pathlib import Path

HEADERS = {'sym': 'symbol\tfile\tlines\tdoc\ttest', 'doc': 'file\tline\tlevel\theading',
           'map': 'glob\trole\tnarrow_test\tsensitive'}
SKIP = {'.git', '.wos', 'outputs', 'node_modules', '.venv', 'venv', '__pycache__'}
TEST = {'test', 'tests'}
SENSITIVE = ('branches', 'brain', 'academy/proposals', 'core/tools/mail')
ROOTS = {'academy', 'branches', 'brain', 'code', 'core', 'datasets', 'docs', 'models', *TEST, *SENSITIVE}
HEADING = re.compile(r'^ {0,3}(#{1,3}|>)[ \t]+(.*)')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)')

def _git(repo: Path, *args: str) -> str:
    # These queries are read-only, including git status's optional index refresh.
    env = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0'}
    try:
        result = subprocess.run(['git', *args], cwd=repo, env=env, capture_output=True,
                                encoding='utf-8', errors='replace')
    except OSError:
        return ''
    return result.stdout if result.returncode == 0 else ''

def tree_sha(repo: Path) -> str:
    sha = _git(repo, 'rev-parse', '--verify', 'HEAD^{tree}').strip()
    return f'{sha}+dirty' if sha and _git(repo, 'status', '--porcelain').strip() else sha or 'no-git'

def _is_fresh(repo: Path, sha: str) -> bool:
    for kind in HEADERS:
        try:
            with (repo / '.wos' / f'{kind}.tsv').open(encoding='utf-8', errors='replace') as stream:
                if stream.readline(len(sha) + 8) != f'#tree={sha}\n':
                    return False
        except OSError:
            return False
    return True

def is_fresh(repo: Path) -> bool:
    sha = tree_sha(repo)
    return sha != 'no-git' and not sha.endswith('+dirty') and _is_fresh(repo, sha)

def _sensitive(path: Path) -> bool:
    name = path.as_posix()
    return 'segredos' in name or any(name == p or name.startswith(p + '/') for p in SENSITIVE)

def _inventory(repo: Path):
    dirs, files = set(), []
    for folder, children, names in os.walk(repo):
        children[:] = [name for name in children if name not in SKIP]
        path = Path(folder)
        dirs.add(path.relative_to(repo))
        for file in (path / name for name in names if name.endswith(('.py', '.md'))):
            if not file.is_symlink() and file.is_file():
                files.append(file.relative_to(repo))
    return dirs, sorted(files, key=Path.as_posix)

def _short(text: str) -> str:
    return ' '.join(text.split())[:80].rstrip()

def _docstring(node, lines: list[str]) -> str:
    if doc := (ast.get_docstring(node) or '').strip():
        return _short(doc.splitlines()[0]) or '-'
    start = node.decorator_list[0].lineno if node.decorator_list else node.lineno
    comment = ''
    for index in range(start - 2, -1, -1):
        if not (line := lines[index].strip()).startswith('#'):
            break
        comment = _short(line.lstrip('#')) or comment
    body = lines[node.lineno:node.body[0].lineno - 1]
    comments = (_short(line.strip().lstrip('#')) for line in body if line.lstrip().startswith('#'))
    return comment or next(filter(None, comments), '-')

def _symbols(repo: Path, dirs: set[Path], files: list[Path]):
    roots = {'core', 'code'} & {p.as_posix() for p in dirs}
    python = [p for p in files if p.suffix == '.py' and not _sensitive(p)]
    tests = {p.name: p.as_posix() for p in reversed(python) if p.name.startswith('test_')}
    for path in python:
        if path.name.startswith('test_') or TEST.intersection(path.parts) or (roots and path.parts[0] not in roots):
            continue
        try:
            with tokenize.open(repo / path) as stream:
                source = stream.read()
            nodes = ast.parse(source).body
        except (OSError, SyntaxError, UnicodeError, RecursionError):
            continue
        lines = source.split('\n')
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                yield (node.name, path.as_posix(), f'{node.lineno}-{node.end_lineno}',
                       _docstring(node, lines), tests.get(f'test_{path.stem}.py', '-'))

def _documents(repo: Path, files: list[Path]):
    for path in (p for p in files if p.suffix == '.md' and not _sensitive(p)):
        try:
            lines = (repo / path).read_text(encoding='utf-8', errors='replace').split('\n')
        except OSError:
            continue
        fence = ''
        for number, line in enumerate(lines, 1):
            if match := FENCE.match(line):
                marker, tail = match.groups()
                if not fence or (marker.startswith(fence) and not tail.strip()):
                    fence = '' if fence else marker
            elif not fence and (match := HEADING.match(line)):
                marker, heading = match.groups()
                if text := _short(re.sub(r'[ \t]+#+[ \t]*$', '', heading) if marker != '>' else heading):
                    yield path.as_posix(), str(number), str(len(marker) if marker != '>' else 0), text

def _map(dirs: set[Path], files: list[Path]):
    selected = {path.parent for path in files if path.name == 'CONTEXT.md'}
    selected.update(path for path in dirs if path.as_posix() in ROOTS or 'segredos' in path.name)
    yield '*segredos*', 'personal', '-', 'yes'
    for path in sorted(selected, key=Path.as_posix):
        name, parts = path.as_posix(), path.parts
        root = parts[0] if parts else ''
        role = ('tests' if TEST.intersection(parts) else root if root in {'core', 'code'}
                else 'personal' if root in {'brain', 'branches'} else 'docs')
        candidates = [path / 'test', path / 'tests']
        if parts[:2] == ('core', 'tools') and len(parts) > 2:
            candidates.append(Path('core/tools/test', *parts[2:]))
        narrow = name if role == 'tests' else next((p.as_posix() for p in candidates if p in dirs), '-')
        yield (f'{name}/**' if parts else '**', role, narrow, 'yes' if _sensitive(path) else 'no')

def _rows(repo: Path, kind: str):
    with (repo / '.wos' / f'{kind}.tsv').open(encoding='utf-8', errors='replace') as stream:
        yield from (line.rstrip('\n') for line in islice(stream, 2, None))

def _write(path: Path, sha: str, header: str, rows: list[tuple[str, ...]]) -> None:
    out = tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf-8', newline='\n')
    temporary = Path(out.name)
    try:
        with out:
            out.write(f'#tree={sha}\n{header}\n')
            for row in rows:
                out.write('\t'.join(re.sub(r'[\t\r\n]', ' ', field) for field in row) + '\n')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

def refresh(repo: Path, force: bool = False) -> dict[str, int]:
    cache = repo / '.wos'
    if cache.is_symlink():
        raise OSError(f'{cache} must be a local directory')
    sha = tree_sha(repo)
    if not force and is_fresh(repo):
        return {kind: sum(1 for _ in _rows(repo, kind)) for kind in HEADERS}
    dirs, files = _inventory(repo)
    tables = {'sym': list(_symbols(repo, dirs, files)), 'doc': list(_documents(repo, files)),
              'map': list(_map(dirs, files))}
    cache.mkdir(exist_ok=True)
    for kind, rows in tables.items():
        _write(cache / f'{kind}.tsv', sha, HEADERS[kind], rows)
    return {kind: len(rows) for kind, rows in tables.items()}

def lookup(repo: Path, query: str, kind: str = 'all', limit: int = 20) -> list[str]:
    if kind != 'all' and kind not in HEADERS:
        raise ValueError(f'unknown LUT kind: {kind}')
    if not is_fresh(repo):
        refresh(repo)
    needle = query.casefold()
    return list(islice((row for table in HEADERS if kind in ('all', table) for row in _rows(repo, table)
                        if needle in row.casefold()), max(0, limit)))

def main() -> int:
    parser = argparse.ArgumentParser(description='Build or query workspace lookup tables.')
    parser.add_argument('--repo', type=Path)
    for flag in ('--check', '--force', '--quiet'):
        parser.add_argument(flag, action='store_true')
    parser.add_argument('--lookup')
    parser.add_argument('--kind', choices=('all', *HEADERS), default='all')
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args()
    top = None if args.repo else _git(Path.cwd(), 'rev-parse', '--show-toplevel').rstrip('\n')
    if not args.repo and not top:
        print('lut: not inside a git repository; pass --repo', file=sys.stderr)
        return 2
    repo = (args.repo or Path(top or '.')).expanduser().resolve()
    if args.check:
        return int(not is_fresh(repo))
    if args.force or (args.lookup is None and (not args.quiet or not is_fresh(repo))):
        counts = refresh(repo, force=args.force)
        if not args.quiet and args.lookup is None:
            print(' '.join(f'{kind}={count}' for kind, count in counts.items()))
    if args.lookup is not None:
        for row in lookup(repo, args.lookup, args.kind, args.limit):
            print(row)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())

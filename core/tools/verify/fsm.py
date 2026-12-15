# Usage: core/run tools/verify/fsm.py [fast|full] [--repo ROOT] [--timeout SECONDS]
"""Run one verification step and return the caller's next action."""
import argparse
import os
import re
import sys
from pathlib import Path

if __name__ == '__main__':
    sys.dont_write_bytecode = True
if __package__:
    from . import contract
else:
    import contract

ADVANCE, NEXT, ASK_LUCAS, ABORT = 0, 10, 20, 30
LEVELS = ('fast', 'full')
DIGEST_LINES = 15
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
TRACE = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>[0-9]{1,9})\b')
LOCATION = re.compile(r'^\s*(?P<file>.+?\.py):(?P<line>[0-9]{1,9})(?=[:\s]|$)')
SPAN = re.compile(r'([0-9]{1,9})-([0-9]{1,9})')


def _symbol(repo: Path, lines: list[str]) -> tuple[int, str] | None:
    locations: dict[Path, list[tuple[int, int]]] = {}
    for index, line in enumerate(lines):
        if match := TRACE.match(line) or LOCATION.match(line):
            path = Path(os.path.abspath(repo / match['file']))
            if path.is_relative_to(repo):
                locations.setdefault(path, []).append((index, int(match['line'])))
    if not locations:
        return None

    # The workspace table can also index a project with its own verification contract.
    # Prefer the last indexed diagnostic, then the narrowest span containing it.
    best = None
    result = None
    for base in (repo, *repo.parents):
        try:
            rows = (base / '.wos/sym.tsv').read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue
        for row in rows:
            fields = row.split('\t')
            if len(fields) != 5 or not (hits := locations.get(base / fields[1])):
                continue
            if not (span := SPAN.fullmatch(fields[2])):
                continue
            first, last = map(int, span.groups())
            for index, number in hits:
                rank = (index, first - last)
                if first <= number <= last and (best is None or rank > best):
                    best = rank
                    result = index, row
    return result


def _digest(repo: Path, label: str, code: int, log: str) -> str:
    lines = [line.rstrip() for line in ANSI.sub('', log).splitlines() if line.strip()]
    symbol = _symbol(repo, lines)
    budget = DIGEST_LINES - 1 - int(symbol is not None)
    tail = lines[-budget:] or ['(no output)']
    if symbol is not None:
        index, row = symbol
        if index < len(lines) - budget:
            tail[0] = lines[index]
        tail.append(f'sym.tsv: {row}')
    return '\n'.join([f'FAIL_DIGEST {label} (exit {code})', *tail])


def verify(repo: Path, level: str = 'fast', timeout: int = 900) -> tuple[int, str]:
    """Return advance on green, next on red, ask on missing prerequisites, or abort."""
    if level not in LEVELS or timeout <= 0:
        return ABORT, 'ABORT expected fast or full and a positive timeout'
    try:
        repo = repo.expanduser().resolve()
        if not repo.is_dir():
            return ABORT, f'ABORT repository directory unavailable: {repo}'
        declared = contract.discover(repo, level)
        if not declared:
            return ASK_LUCAS, f'ASK_LUCAS no verify:{level} contract in {repo}'
        label = declared[0]
        code, log = contract.run(repo, declared, timeout)
    except (OSError, RuntimeError, ValueError) as error:
        return ABORT, f'ABORT {error}'
    except KeyboardInterrupt:
        return ABORT, 'ABORT verification interrupted'

    if code is None:
        return ASK_LUCAS, f'ASK_LUCAS {label}: {log}'
    if code == 0:
        return ADVANCE, f'ADVANCE {label}'
    return (NEXT if code > 0 else ABORT), _digest(repo, label, code, log)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(ABORT, f'ABORT {message}\n')


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog='Exit codes are 0 advance, 10 next, 20 ask Lucas, and 30 abort.')
    parser.add_argument('level', choices=LEVELS, nargs='?', default='fast')
    parser.add_argument('--repo', type=Path, default=Path('.'))
    parser.add_argument('--timeout', type=int, default=900, metavar='SECONDS')
    args = parser.parse_args(argv)
    code, message = verify(args.repo, args.level, args.timeout)
    print(message)
    return code


if __name__ == '__main__':
    raise SystemExit(main())

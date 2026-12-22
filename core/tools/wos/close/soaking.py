# Track the real sessions that exercise shipped ROADMAP items.
import argparse
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

CLOSE = Path(__file__).resolve().parent
ROOT = CLOSE.parents[3]
if __name__ == '__main__':
    sys.dont_write_bytecode = True
sys.path[:0] = [str(CLOSE), str(ROOT / 'core/hooks')]
from agora import TAG, _lines  # noqa: E402
from platform_law import locked  # noqa: E402

HEADER = 'ts\tfeature\tsession\tkind\tdetail'
STATUSES = ('dead', 'soaking', 'graduated')
PLACEHOLDERS = {'', '-', 'register'}
SEPARATORS = str.maketrans({char: ' ' for char in '\t\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029'})
REPORT_LIMIT = 12


def default_fires_path(repo: Path) -> Path:
    if fires := os.environ.get('WOS_FIRES_PATH'):
        return Path(fires)
    if state := os.environ.get('WOS_SESSION_STATE'):
        return Path(state) / 'fires.tsv'
    return repo / 'core/state/fires.tsv'


def _rows(stream: TextIO) -> Iterator[list[str]]:
    for line in stream:
        fields = line.rstrip('\r\n').split('\t')
        if len(fields) == 5:
            yield fields


@contextmanager
def _writer(path: Path) -> Iterator[tuple[TextIO, str]]:
    with locked(path.with_name(path.name + '.flock')):
        with path.open('a+', encoding='utf-8', newline='\n') as stream:
            stream.seek(0)
            header = stream.readline()
            if header and header.rstrip('\r\n') != HEADER:
                raise ValueError(f'{path}: expected the soaking TSV header')
            yield stream, header


def _append(stream: TextIO, header: str, feature: str, session: str, kind: str, detail: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    row = '\t'.join(field.translate(SEPARATORS) for field in (stamp, feature, session, kind, detail))
    if header:
        # A manually edited log may be missing the final newline. Keep the next row separate.
        stream.seek(0, os.SEEK_END)
        stream.buffer.seek(-1, os.SEEK_END)
        prefix = '' if stream.buffer.read(1) == b'\n' else '\n'
    else:
        prefix = HEADER + '\n'
    stream.write(prefix + row + '\n')


def register(feature: str, detail: str = '', path: Path | None = None,
             repo: Path | None = None) -> bool:
    feature = feature.translate(SEPARATORS)
    with _writer(path if path is not None else default_fires_path(repo or ROOT)) as (stream, header):
        if any(name == feature and kind == 'register' for _, name, _, kind, _ in _rows(stream)):
            return False
        _append(stream, header, feature, 'register', 'register', detail)
    return True


def record_fire(feature: str, session: str, kind: str = 'fire', detail: str = '',
                path: Path | None = None, repo: Path | None = None) -> None:
    if kind.strip().lower() == 'register':
        raise ValueError('record_fire kind cannot be register; use register()')
    if path is None and not os.environ.get('WOS_FIRES_PATH') and not os.environ.get('WOS_SESSION_STATE'):
        if os.environ.get('PYTEST_CURRENT_TEST') or session.strip().lower().startswith('test-'):
            return
    with _writer(path if path is not None else default_fires_path(repo or ROOT)) as (stream, header):
        _append(stream, header, feature, session, kind, detail)


def parse_soaking_tags(repo: Path) -> list[str]:
    tags = []
    for path in (repo / 'ROADMAP.md', *sorted((repo / 'core').glob('ROADMAP*.md'))):
        if not path.is_file():
            continue
        soaking = False
        for line in _lines(path):
            if line.startswith('## '):
                soaking = line.rstrip() == '## Soaking'
            elif soaking:
                tags.extend(TAG.findall(line))
    return list(dict.fromkeys(tags))


def _read(path: Path) -> Iterator[list[str]]:
    try:
        with path.open(encoding='utf-8', newline='\n') as stream:
            if stream.readline().rstrip('\r\n') == HEADER:
                yield from _rows(stream)
    except FileNotFoundError:
        pass


def audit(repo: Path, path: Path | None = None, min_sessions: int = 2) -> dict[str, dict]:
    registered, fires, sessions = {}, Counter(), defaultdict(set)
    for _, feature, session, kind, detail in _read(path if path is not None else default_fires_path(repo)):
        if kind == 'register':
            registered.setdefault(feature, detail)
        else:
            norm = session.strip().lower()
            if norm not in PLACEHOLDERS:
                fires[feature] += 1
                sessions[feature].add(norm)

    result = {}
    for feature in sorted(registered.keys() | set(parse_soaking_tags(repo))):
        count, distinct = fires[feature], len(sessions[feature])
        status = 'dead' if not count else 'graduated' if distinct >= min_sessions else 'soaking'
        result[feature] = dict(fires=count, sessions=distinct, status=status, detail=registered.get(feature, ''))
    return result


def live(repo: Path, path: Path | None = None, min_sessions: int = 2) -> dict[str, dict]:
    """Keep graduates only while their tags are in a Soaking section."""
    tagged = set(parse_soaking_tags(repo))
    return {feature: item for feature, item in audit(repo, path, min_sessions=min_sessions).items()
            if item['status'] != 'graduated' or feature in tagged}


def format_report(result: dict[str, dict], min_sessions: int = 2) -> list[str]:
    groups = defaultdict(list)
    ordered = sorted(result, key=lambda feature: (STATUSES.index(result[feature]['status']), feature))
    for feature in ordered:
        item = result[feature]
        if item['status'] == 'dead':
            label = 'DEAD-ON-ARRIVAL (0 fires)'
        elif item['status'] == 'soaking':
            label = f"SOAKING ({item['sessions']}/{min_sessions} sessions)"
        else:
            label = f'GRADUATED (>={min_sessions} sessions, ready to leave ROADMAP)'
        detail = f" — {item['detail']}" if item['detail'] else ''
        groups[label].append(f'{feature}{detail}')
    if len(result) <= REPORT_LIMIT:
        return [f'{label}: {item}' for label, items in groups.items() for item in items]
    lines = [f'{label}: {", ".join(items)}' for label, items in groups.items()]
    if len(lines) > REPORT_LIMIT:
        last = REPORT_LIMIT - 1
        return [*lines[:last], ' | '.join(lines[last:])]
    return lines


def summary_line(repo: Path, path: Path | None = None) -> str:
    counts = Counter(item['status'] for item in live(repo, path).values())
    return ' '.join(f'{status}={counts[status]}' for status in STATUSES) if counts else 'none'


def main() -> int:
    parser = argparse.ArgumentParser(description='Register and audit live telemetry for ROADMAP items.')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--audit', action='store_true')
    mode.add_argument('--register', metavar='FEATURE')
    mode.add_argument('--fire', nargs=2, metavar=('FEATURE', 'SESSION'))
    parser.add_argument('--strict', action='store_true', help='exit 1 if an audit finds dead items')
    parser.add_argument('--detail', default='')
    parser.add_argument('--kind', default='fire')
    parser.add_argument('--repo', type=Path, default=ROOT)
    parser.add_argument('--fires', type=Path)
    args = parser.parse_args()
    if args.strict and not args.audit:
        parser.error('--strict requires --audit')
    try:
        if args.audit:
            result = audit(args.repo, args.fires)
            for line in format_report(result):
                print(line)
            return int(args.strict and any(item['status'] == 'dead' for item in result.values()))
        if args.register is not None:
            register(args.register, args.detail, path=args.fires, repo=args.repo)
        else:
            record_fire(*args.fire, args.kind, args.detail, path=args.fires, repo=args.repo)
    except (OSError, ValueError) as error:
        parser.exit(1, f'soaking: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

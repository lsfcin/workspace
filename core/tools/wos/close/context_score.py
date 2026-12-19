# Automated end-of-session scores from recorded peak input windows.
from collections import defaultdict
from collections.abc import Iterable
import json
from pathlib import Path
import re
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'session'))
from file_law import load_limits  # noqa: E402
from handoff import records, transcript  # noqa: E402
import session_turns  # noqa: E402

ANCHORS = (('CTX_WARN', 10), ('CTX_LOUD', 7.5), ('CTX_HIGH', 5),
           ('CTX_CRITICAL', 2.5), ('CTX_HARD', 0))


def grade(peak: int, limits: dict[str, int]) -> float:
    points = [(limits[key], score) for key, score in ANCHORS]
    if peak <= points[0][0]:
        return points[0][1]
    for (low, high_grade), (high, low_grade) in zip(points, points[1:]):
        if peak <= high:
            return high_grade + (low_grade - high_grade) * (peak - low) / (high - low)
    return points[-1][1]


def peak_input(path: Path, *, sidechain: bool = False) -> int | None:
    try:
        return max((row[0] for row in session_turns.responses(path, sidechain).values()), default=0) or None
    except (OSError, TypeError, ValueError, AttributeError):
        return None


def codex_family(session: str) -> tuple[Path | None, list[Path]]:
    root = None
    children = defaultdict(list)
    for path in session_turns.CODEX_ROOT.rglob('rollout-*.jsonl'):
        try:
            with path.open(encoding='utf-8') as stream:
                row = json.loads(stream.readline())
            meta = row.get('payload') if row.get('type') == 'session_meta' else None
            if not isinstance(meta, dict) or not isinstance(sid := meta.get('id'), str):
                continue
            if sid == session:
                root = path
            elif isinstance(parent := meta.get('parent_thread_id'), str):
                children[parent].append((sid, path))
        except (OSError, ValueError, AttributeError):
            continue
    seen, pending, paths = {session}, [session], []
    while pending:
        for sid, path in children.pop(pending.pop(), ()):
            if sid not in seen:
                seen.add(sid)
                pending.append(sid)
                paths.append(path)
    return root, paths


def claude_children(path: Path) -> list[int | None]:
    folder = path.parent / path.stem / 'subagents'
    logs = {log.stem.removeprefix('agent-'): log for log in folder.glob('agent-*.jsonl')}
    for row in records(path):
        result = row.get('toolUseResult')
        if isinstance(result, dict) and isinstance(agent := result.get('agentId'), str) and agent:
            logs.setdefault(agent, None)
    return [peak_input(log, sidechain=True) if log else None for log in logs.values()]


def format_report(session: str, cwd: Path, *, delegated: Iterable[int | None] = ()) -> str:
    if not re.fullmatch(r'[A-Za-z0-9_-]+', session or ''):
        return ''
    codex, children = codex_family(session)
    if codex or children:
        orchestrator = peak_input(codex) if codex else None
        native = [peak_input(path) for path in children]
    else:
        claude = transcript(session, 'claude', cwd)
        orchestrator = peak_input(claude) if claude else None
        native = claude_children(claude) if claude else []
    delegated = list(delegated)
    limits = load_limits()
    measured = [peak for peak in [*native, *delegated] if peak]
    total = len(native) + len(delegated)
    own = grade(orchestrator, limits) if orchestrator else None
    part = f'orchestrator {own:.2f}/10 (peak {orchestrator:,} tok)' if own is not None else 'orchestrator unavailable'
    if not total:
        return f'[Context score] {part} · no workers recorded'
    coverage = (f'native {sum(bool(peak) for peak in native)}/{len(native)}, '
                f'delegate {sum(bool(peak) for peak in delegated)}/{len(delegated)}')
    worker_mean = mean(grade(peak, limits) for peak in measured) if measured else None
    workers = (f'worker mean {worker_mean:.2f}/10 (peak up to {max(measured):,} tok; {coverage})'
               if worker_mean is not None else f'worker mean unavailable ({coverage})')
    final = f'{(own + worker_mean) / 2:.2f}/10' if own is not None and len(measured) == total else 'incomplete'
    return f'[Context score] {final} · {part} · {workers}'

#!/usr/bin/env python3
# Stop — hand Lucas the close report that roundup armed, on the one channel the model never reads.
#
# Silent on every turn but the close: Stop fires after EVERY response (why notify.py refused it),
# so this does nothing unless core/tools/wos/close/report.py finds this session's marker. Then it
# either asks the agent once for a missing handoff block (decision: block, the only Stop channel
# that reaches the model) or emits the report as systemMessage, which addresses Lucas alone
# (core/hooks/SPECS.md). The report's content and rules live in report.py, not here.
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def _import_paths(*directories: Path):
    original = sys.path
    sys.path = [*(str(directory) for directory in directories), *original]
    try:
        yield
    finally:
        # Several dependencies add paths of their own during import.
        sys.path = original


def _orchestration_audit(session_id: str) -> str:
    """Zero-token orchestration audit from plan diff and delegation scoreboard."""
    tools_dir = Path(__file__).resolve().parents[2] / 'tools'
    with _import_paths(tools_dir / 'delegate', tools_dir):
        import plan
        import pool
        import produce
        import score

        parts = []
        override = os.environ.get('WOS_DELEGATE_STATE')
        state = Path(override) if override else pool.STATE
        diff = plan.diff_plan(state_dir=state, session_id=session_id)
        if diff and diff != 'plan-diff: no plans found':
            parts.append(diff)
        if produce.RUNS.is_file() and (board := score.scoreboard(produce.RUNS, window=5)):
            parts.append(board)
    return '[Orchestration Audit]\n' + '\n'.join(parts) if parts else ''


def _close_payload() -> dict[str, str] | None:
    core = Path(__file__).resolve().parents[2]
    with _import_paths(core / 'hooks'):
        import feature_law

        if not feature_law.is_enabled('close-report'):
            return None
        from hook_input import parse_stdin

        _raw, _tool, _tool_input, session_id, _cwd = parse_stdin()
        if not session_id:
            return None
        with _import_paths(core / 'tools' / 'wos' / 'close'):
            import report

            result = report.deliver(session_id)
    if not result:
        return None

    kind, text = result
    try:
        audit = _orchestration_audit(session_id)
    except Exception as error:
        audit = f'[Orchestration Audit] failed: {error}'
    if kind == 'ask':
        payload = {'decision': 'block', 'reason': text}
        if audit:
            payload['systemMessage'] = audit
        return payload
    body = f'{text}\n{audit}' if text and audit else (text or audit)
    return {'systemMessage': body}


def main() -> int:
    try:
        if payload := _close_payload():
            print(json.dumps(payload))
    except Exception as error:
        # A Stop-hook failure must leave the turn free to end.
        print(json.dumps({'systemMessage': f'close report failed: {error}'}))
    return 0


if __name__ == '__main__':
    sys.exit(main())

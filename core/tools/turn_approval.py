"""Prove that a plan was answered by a later human turn."""
import json, os, sys
from datetime import datetime, timezone
from glob import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hooks'))
from platform_law import session_state  # noqa: E402

_PROC = Path('/proc')
_HOST_INIT = {'systemd', 'init', 'upstart', 'launchd', 'openrc-init', 's6-svscan', 'runit', 'tini', 'dumb-init'}
_SESSION_ENV = {
    'claude': ('CLAUDE_CODE_SESSION_ID',),
    'agy': ('ANTIGRAVITY_ROOT_CONVERSATION_ID', 'ANTIGRAVITY_CONVERSATION_ID'),
    'codex': ('CODEX_THREAD_ID',),
}


def take_code(argv: list[str] | None = None) -> str:
    """Remove the approval option before the command's parser runs."""
    argv = sys.argv if argv is None else argv
    for i, arg in enumerate(argv):
        if arg.startswith('--approve='):
            return argv.pop(i).split('=', 1)[1]
        if arg == '--approve':
            if i + 1 == len(argv):
                sys.exit('--approve needs the CODE the plan printed')
            code = argv[i + 1]
            del argv[i:i + 2]
            return code
    return ''


def _ancestors() -> list[tuple[int, str]]:
    chain, pid = [], os.getpid()
    while pid >= 1:
        try:
            fields = dict(line.split(':', 1) for line in
                          (_PROC / str(pid) / 'status').read_text(encoding='utf-8', errors='replace').splitlines()
                          if ':' in line)
            chain.append((pid, fields['Name'].strip().lower()))
            parent = int(fields['PPid'])
        except (OSError, KeyError, ValueError):
            break
        if pid == 1 or parent == pid:
            break
        pid = parent
    return chain


def _provider(name: str) -> str:
    if 'claude' in name:
        return 'claude'
    if 'codex' in name:
        return 'codex'
    return 'agy' if name == 'agy' or 'antigravity' in name or 'language_server' in name else ''


def _entries(path: Path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                entry = json.loads(line)
                if not isinstance(entry, dict):
                    raise ValueError('expected JSONL objects')
                yield entry


def _parse_iso(value) -> float:
    stamp = datetime.fromisoformat(value)
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()


def _agy(sid: str) -> tuple[str, float, str]:
    root = Path(os.environ.get('ANTIGRAVITY_APP_DATA_DIR') or Path.home() / '.gemini/antigravity-cli')
    path = root / 'brain' / sid / '.system_generated/logs/transcript.jsonl'
    last = None
    for entry in _entries(path):
        if entry.get('type') == 'USER_INPUT' and entry.get('source') == 'USER_EXPLICIT':
            last = entry
    if last is None or type(last.get('step_index')) not in (int, str) or not last.get('created_at'):
        return '', 0., 'expected USER_INPUT/USER_EXPLICIT with step_index and created_at'
    return str(last['step_index']), _parse_iso(last['created_at']), ''


def _text(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [b.get('text', '') for b in value if isinstance(b, dict) and isinstance(b.get('text'), str)]
        return ''.join(parts) if parts else None
    return None


def _claude(sid: str) -> tuple[str, float, str]:
    root = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude') / 'projects'
    matches = sorted({p.resolve(): p for p in root.glob(f'*/{escape(sid)}.jsonl')}.values(),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    if not matches:
        return '', 0., 'session transcript not found'
    if len(matches) > 1:
        return '', 0., 'ambiguous session transcript matches'
    queued, dequeued, last, times = [], [], None, ()
    for entry in _entries(matches[0]):
        kind, origin = entry.get('type'), entry.get('origin')
        if kind == 'queue-operation':
            op, text = entry.get('operation'), _text(entry.get('content'))
            if op == 'enqueue' and text is not None:
                queued.append((text, entry.get('timestamp')))
            elif op == 'remove' and text is not None:
                queued = [item for item in queued if item[0] != text]
            elif op == 'dequeue':
                for index, (pending, _) in enumerate(queued):
                    if text is None or pending == text:
                        dequeued.append(queued.pop(index))
                        break
        elif kind == 'user' and isinstance(origin, dict) and origin.get('kind') == 'human' and not entry.get('isMeta'):
            last, times = entry, (entry.get('timestamp'),)
            message = entry.get('message')
            text = _text(message.get('content')) if isinstance(message, dict) else None
            if text is not None:
                for inbox in (dequeued, queued):
                    index = next((i for i, (pending, _) in enumerate(inbox) if pending == text), None)
                    if index is not None:
                        times += (inbox.pop(index)[1],)
                        break
    pid = last.get('promptId') if last else None
    if last is None or type(pid) not in (int, str) or not str(pid):
        return '', 0., 'expected a human user entry with promptId and timestamp'
    return str(pid), min(map(_parse_iso, times)), ''


def _codex(sid: str) -> tuple[str, float, str]:
    turn = session_state(f'turn_{sid}').read_text(encoding='utf-8').strip()
    return turn, int(turn) / 1e9, ''


def _inspect() -> tuple[str, str, str, float, str]:
    chain = _ancestors()
    provider = next((p for _, name in chain if (p := _provider(name))), '')
    if not provider:
        provider = next((p for p, keys in _SESSION_ENV.items() if any(k in os.environ for k in keys)), '')
    if not provider:
        init = dict(chain).get(1)
        sandbox = init not in _HOST_INIT if init else hasattr(os, 'uname') and os.uname().sysname == 'Linux'
        return '', '', '', 0., 'sandbox or host init unavailable' if sandbox else ''
    sid = next((s for key in _SESSION_ENV[provider] if (s := os.environ.get(key))), '')
    if not sid:
        return provider, '', '', 0., 'session ID unavailable'
    if sid in ('.', '..') or any(char in sid for char in '/\\:\0'):
        return provider, '', '', 0., 'invalid session ID'
    try:
        turn, stamp, diag = {'agy': _agy, 'claude': _claude, 'codex': _codex}[provider](sid)
    except OSError as exc:
        return provider, sid, '', 0., f'turn proof unreadable ({exc.strerror or type(exc).__name__})'
    except (ValueError, TypeError, OverflowError):
        return provider, sid, '', 0., 'invalid transcript schema or turn stamp'
    if not diag and (not turn or not stamp > 0):
        diag = 'invalid turn ID or timestamp'
    return provider, sid, turn, stamp, diag


def identity() -> tuple[str, str, float]:
    _, sid, turn, stamp, diag = _inspect()
    return (sid, turn, stamp) if not diag else ('', '', 0.)


def unanswered(plan: dict, code: str = '') -> str:
    provider, sid, turn, stamp, diag = _inspect()
    if not provider:
        if not diag and code and sys.stdin.isatty() and sys.stdout.isatty():
            return ''
        return f'turn_approval.py: {diag or "approval requires a human terminal and a code"}.'
    if diag:
        return f'turn_approval.py: {provider} transcript/turn proof unavailable ({diag}).'
    if not plan.get('sid') or plan['sid'] != sid:
        return 'The plan belongs to a different or unknown session.'
    if not plan.get('turn') or plan['turn'] == turn:
        return 'The plan requires a later human turn (same turn or missing plan turn).'
    created = plan.get('created')
    if type(created) not in (int, float) or not 0 < created < stamp:
        return 'The human turn must have been submitted after the plan was created.'
    return ''

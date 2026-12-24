# Approve one extreme worker call against its payload and watched files.
from __future__ import annotations

import hashlib, json, os, re, secrets, shlex, stat, sys, time
from itertools import islice
from pathlib import Path

import yaml

if __name__ == '__main__':  # The feature registry also checks the switch by running this file.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import delegation, plan_route, pool, secret_law, tool_law, turn_approval, workers
import platform_law

EXIT, TTL_S = 77, 900
MAX_ENTRIES, MAX_BYTES = 2_000, 64 * 1024 * 1024
ASK = 'core/run tools/delegate/ask'
_HEADER = re.compile(r'^' + re.escape(delegation.RETURN_FORMAT) +
                     r'\n\n# Task\ngoal: (?s:.*?)\nwork: [^\n]+  \(attempt \d+ of \d+\)\n'
                     r'(deadline: \d+s\n)?budget: ~\d+ tokens\n'
                     r'Return status: split early if finishing would require broad exploration exceeding this budget\.\n', re.M)
_code, _spent, _watched = '', None, None


class SpendStop(Exception):
    """An extreme worker call could not be approved."""

def live() -> bool:
    return tool_law.feature_law.is_enabled('spend-approval')

def reset(code=''):
    global _code, _spent, _watched
    _code, _spent, _watched = code, None, None

def guarded(main) -> int:
    reset(turn_approval.take_code())
    try:
        return main()
    except SpendStop as exc:
        print(f'spend: {exc}', file=sys.stderr)
        return EXIT

def watch(root, paths):
    """Remember write paths without inspecting them until an extreme call."""
    global _watched
    _watched = Path(root), tuple(map(os.fspath, paths))

def _state() -> Path:
    return Path(os.environ.get('WOS_DELEGATE_STATE') or pool.STATE)

def _snapshot(root, paths):
    names = sorted(set(paths))
    if len(names) > MAX_ENTRIES:
        raise SpendStop(f'watched paths exceed {MAX_ENTRIES:,} entries')
    slots, remaining = MAX_ENTRIES, MAX_BYTES
    for name in names:
        first = root / name
        pending = [first]
        while pending:
            path = pending.pop()
            rel = Path(name).as_posix() if path == first else f'{Path(name).as_posix()}/{platform_law.rel(path, first)}'
            try:
                info = path.lstat()
            except FileNotFoundError:
                if path != first:
                    raise
                yield rel, 'absent'
                continue
            link = os.readlink(path) if stat.S_ISLNK(info.st_mode) else None
            if link is not None:
                info = path.stat()
            if stat.S_ISDIR(info.st_mode):
                if link is not None and path != first:
                    raise SpendStop(f'watched directory symlink: {path}')
                yield rel, 'directory', link
                with os.scandir(path) as listing:
                    visible = (child.name for child in listing if child.name not in ('.git', '__pycache__'))
                    children = list(islice(visible, slots + 1))
                slots -= len(children)
                if slots < 0:
                    raise SpendStop(f'watched directories exceed {MAX_ENTRIES:,} entries')
                pending.extend(path / child for child in sorted(children, reverse=True))
                continue
            if not stat.S_ISREG(info.st_mode):
                raise SpendStop(f'unsupported watched path: {path}')
            if info.st_size > remaining:
                raise SpendStop('watched files exceed the 64 MB limit')
            content = hashlib.sha256()
            with path.open('rb') as stream:
                while chunk := stream.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise SpendStop('watched files exceed the 64 MB limit')
                    content.update(chunk)
            yield rel, info.st_mode, link, content.hexdigest()

def _digest(worker, model, payload, role):
    if (header := _HEADER.search(payload)) and header[1]:
        payload = payload[:header.start(1)] + payload[header.end(1):]
    try:
        files = list(_snapshot(*_watched)) if _watched else []
    except OSError as exc:
        raise SpendStop(f'cannot hash watched paths ({exc})') from exc
    return hashlib.sha256(json.dumps([worker, model, role, payload, files]).encode()).hexdigest()

def _mint(digest):
    provider, sid, turn, _, diag = turn_approval._inspect()
    if diag or (provider and not (sid and turn)):
        raise SpendStop(f'cannot issue CODE ({diag or "session or turn unavailable"})')
    code = secrets.token_hex(6)
    path = _state() / f'spend_{code}.json'
    ticket = dict(created=time.time(), sid=sid, turn=turn, digest=digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(ticket, stream)
    hint = '' if sys.stdin.isatty() and sys.stdout.isatty() else (
        '\n    In a human terminal, pass the prompt by file and use --out FILE for the reply.')
    raise SpendStop(f'CODE {code} expires in {TTL_S} seconds. After a later human turn, run:'
                    f'\n    {ASK} {shlex.join([*sys.argv[1:], "--approve", code])}{hint}')

def _claim(digest):
    if not re.fullmatch(r'[0-9a-f]{12}', _code):
        raise SpendStop('invalid CODE')
    path = _state() / f'spend_{_code}.json'
    claimed = path.with_suffix('.claimed')
    try:
        ticket = json.loads(path.read_text(encoding='utf-8'))
        created = ticket['created']
        if type(created) not in (int, float) or not 0 <= time.time() - created < TTL_S:
            raise SpendStop('expired CODE')
        if ticket['digest'] != digest:
            raise SpendStop('CODE does not match the payload or watched paths')
        if why := turn_approval.unanswered(ticket, _code):
            raise SpendStop(why)
        if time.time() - created >= TTL_S:
            raise SpendStop('expired CODE')
        path.rename(claimed)  # Only the process that moves the pending file may call.
    except FileNotFoundError as exc:
        raise SpendStop('CODE is unknown, in use, or spent') from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise SpendStop('invalid CODE record') from exc
    return path, claimed

def charge(row, call, worker, payload, role='-', *args, **kwargs) -> workers.Result:
    global _spent
    if not plan_route.extreme(row) or not live():
        return call(worker, payload, role, *args, **kwargs)
    model, harness = row['id'], row['harness']
    if _spent:
        return workers.Result(worker, model, 'spent', 'a new CODE is required', 0.)
    if harness not in workers.ADAPTERS or not workers.find(harness):
        return workers.Result(worker, model, 'missing', f'{harness} executable unavailable', 0.)
    if found := secret_law.scan_text(payload, Path('prompt')):
        return workers.Result(worker, model, 'secret-blocked', f'blocked outbound secret: {found[0]}', 0.)
    digest = _digest(worker, model, payload, role)
    try:
        if not _code:
            _mint(digest)
        path, claimed = _claim(digest)
    except OSError as exc:
        raise SpendStop(f'cannot access CODE state ({exc})') from exc
    _spent = worker, 'fail'
    try:
        result = call(worker, payload, role, *args, **kwargs)
        _spent = worker, result.status
        return result
    finally:
        try:
            if _spent[1] == 'busy':
                claimed.rename(path)
                _spent = None
            else:
                claimed.unlink()
        except OSError:
            print('spend: could not update claimed CODE state', file=sys.stderr)

def retry(contract, report) -> str:
    report_status = report.partition('\n')[0].removeprefix('status: ')
    if not _spent or report_status == 'ok':
        return ''
    worker, status = _spent
    if status == 'ok':
        status = report_status
    spent = f'\nspend: this CODE was spent ({status}). A rerun requires a new CODE.'
    evidence = report.partition('\n## Last Failure\n')[2].strip()
    if not evidence or report_status != 'fail' or status != 'fail':
        return spent + '\n'
    n, of = delegation.parse(contract)['attempt']
    if n >= of:
        return spent + ' Re-plan before another call.\n'
    head, body = contract[4:].split('\n---\n', 1)
    fields = yaml.safe_load(head) or {}
    fields['attempt'] = f'{n + 1}/{of}'
    body = re.sub(r'(?ms)^## Last Failure[ \t]*\n.*?(?=^## |\Z)', '', body)
    evidence = re.sub(r'(?m)^## ', '### ', evidence)
    text = delegation.render_contract(fields, f'{body.rstrip()}\n\n## Last Failure\n{evidence}')
    path = _state() / f'spend_retry_{secrets.token_hex(6)}.md'
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    except OSError:
        print('spend: could not write the retry contract', file=sys.stderr)
        return spent + '\n'
    return f'{spent} Read the kept copy if present. Retry {n + 1}/{of}:\n    {ASK} --only {shlex.join([worker, str(path)])}\n'


if __name__ == '__main__':
    tool_law.require('spend-approval')

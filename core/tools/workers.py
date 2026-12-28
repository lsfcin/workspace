from __future__ import annotations

import datetime
import json, os, pathlib, re, shutil, signal, statistics, sys, time
from typing import NamedTuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import secret_law  # noqa: E402
import worker_guard  # noqa: E402
import worker_usage  # noqa: E402
from worker_guard import BUSY as BUSY, active_workers as active_workers, busy_pools as busy_pools  # noqa: E402
ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG, MODELS = (ROOT / 'core' / f'{name}.txt' for name in ('workers', 'models'))
LOG = ROOT / 'core' / 'state' / 'workers.tsv'
TIMEOUT = 900  # the ceiling, and the deadline of a worker with too few ok calls to measure
WRITE_TIMEOUT = 3600  # a worker that writes files (Lucas, 2026-12-26: 15 min cut good work); its copy shows whether it still advances
FLOOR_S, MIN_OK = 120, 5
RECENT_HOURS, MIN_RECENT_CALLS = 24, 30
COOLDOWNS_H = (6, 24, 72)  # the 1st, 2nd, 3rd+ quota miss in a row keeps a worker out this long; an ok call clears the run
HOME = pathlib.Path.home()
SESSION_ENV = ('WOS_SESSION_ID', 'WOS_SESSION', 'CLAUDE_CODE_SESSION_ID',
               'CODEX_THREAD_ID', 'CODEX_SESSION_ID', 'CLAUDE_SESSION_ID',
               'ANTIGRAVITY_CONVERSATION_ID')
PLACES = {
    'codex': ('CODEX', ('/usr/lib/chatgpt/resources/codex',)),
    'agy': ('AGY', (str(HOME / '.local/bin/agy'),)),
    'opencode': ('OPENCODE', (str(HOME / '.opencode/bin/opencode'),)),
    'ollama': ('OLLAMA', ('/usr/local/bin/ollama',)),
    'claude': ('CLAUDE', (str(HOME / '.local/bin/claude'),)),
}
MARKS = {
    'quota': ('usage limit', 'resource_exhausted', 'quota reached', 'quota exceeded', 'rate limit', 'rate-limited'),
    'no-login': ('not logged in', 'please log in', 'unauthorized', 'login required'),
}
OOM_MARKS = (worker_guard.OOM_KILL.lower(), 'out of memory', 'cannot allocate memory', 'memoryerror')
ANSWER_FLOOR = 400  # chars; every vendor's quota or login notice seen so far is under 200
class Result(NamedTuple):
    worker: str
    model: str
    status: str
    text: str
    seconds: float
    tokens: int = 0
    cached_tokens: int = 0
def table(path: pathlib.Path) -> list[dict]:
    rows, head = [], None
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('# ') and '\t' in line:
            head = line[2:].split('\t')
        elif line.strip() and not line.startswith('#') and head:
            rows.append(dict(zip(head, line.split('\t'))))
    return rows
def catalog() -> list[dict]:
    facts = {m['model']: m for m in table(MODELS)}
    return [{**facts.get(r['model'], {}), **r} for r in table(CATALOG)]
def calls() -> list[list[str]]:
    lines = LOG.read_text(encoding='utf-8').splitlines() if LOG.is_file() else []
    return [f for f in (line.split('\t') for line in lines) if len(f) >= 6]
def delegated_contexts(session: str) -> list[int | None]:
    """Return one observed peak or unknown per logged worker attempt in this session."""
    path = LOG.with_name('worker-context.tsv')
    if not path.is_file():
        return []
    with path.open(encoding='utf-8') as stream:
        rows = (line.rstrip('\n').split('\t') for line in stream)
        return [int(peak) if peak.isdigit() else None for sid, peak in (row for row in rows if len(row) == 2)
                if sid == session]
def cooling(worker: str, now: str = '') -> str:
    last, run = '', 0
    for f in calls():
        if f[1] == worker and f[4] in ('quota', 'ok'):
            last, run = (f[0], run + 1) if f[4] == 'quota' else ('', 0)
    stamp = lambda s: time.mktime(time.strptime(s, '%Y-%m-%dT%H:%M'))  # noqa: E731
    hours = COOLDOWNS_H[min(run, len(COOLDOWNS_H)) - 1] if run else 0
    return last if last and stamp(now or time.strftime('%Y-%m-%dT%H:%M')) - stamp(last) < hours * 3600 else ''
def deadline(worker: str, role: str = '-', write: bool = False) -> int:
    """WRITE_TIMEOUT to write; to answer, min(ceiling, max(floor, 3 × p90)) of ok calls in this role (a draft outlasts a verdict); the ceiling under MIN_OK."""
    if write:
        return WRITE_TIMEOUT
    oks = [float(f[5]) for f in calls() if f[1] == worker and f[3] == role and f[4] == 'ok']
    return TIMEOUT if len(oks) < MIN_OK else int(min(TIMEOUT, max(FLOOR_S, 3 * statistics.quantiles(oks, n=10)[-1])))
def chain(now: str = '') -> list[dict]:
    busy = busy_pools()
    return sorted((r for r in catalog() if r['chain'] != '-' and r['depleted'] == '-'
                   and r.get('pool') not in busy and not cooling(r['worker'], now)),
                  key=lambda r: int(r['chain']))
def find(harness: str) -> str | None:
    env, places = PLACES[harness]
    return next((p for p in (os.environ.get(env), shutil.which(harness), *places) if p and os.access(p, os.X_OK)), None)
def _exit_signal(code: int) -> str:
    number = -code if code < 0 else code - 128
    try:
        return signal.Signals(number).name
    except ValueError:
        return f'SIGRTMIN+{number - signal.SIGRTMIN}' if number in signal.valid_signals() else ''
def run(cmd: list[str], cwd: str | None = None, timeout: int = TIMEOUT, **metadata) -> tuple[int, str]:
    code, out, err = worker_guard.spawn(cmd, cwd=cwd, timeout=timeout, **metadata)
    if not code or (code == BUSY and err.startswith(worker_guard.BUSY_PREFIX)):
        return code, out + err
    name = _exit_signal(code)
    detail = ' (SIGKILL, OOM possible)' if name == 'SIGKILL' else f' ({name})' if name else ''
    prefix = f'exit {code}{detail}; stderr: '
    # ask and the worker log both keep only the last 160 characters.
    tail = (' '.join(err[-160:].split()) or '(empty)')[-(160 - len(prefix)):]
    return code, f'{out}\n{err}\n{prefix}{tail}'
def classify(code: int, text: str) -> str:
    # agy can exit 0 on quota; only short replies or failures are checked for its notices.
    if code == 0 and len(text.strip()) > ANSWER_FLOOR:
        return 'ok'
    if code == 124:
        return 'timeout'
    if code == BUSY and text.startswith(worker_guard.BUSY_PREFIX):
        return 'busy'
    low = text.lower()
    if code and any(mark in low for mark in OOM_MARKS):
        return 'oom'
    if _exit_signal(code):
        return 'signal'
    notice = next((s for s, marks in MARKS.items() if any(m in low for m in marks)), '')
    return notice or ('missing' if code == 127 else 'ok' if not code and low.strip() else 'unknown')
_events, _tokens = worker_usage._events, worker_usage._tokens
def _codex(exe, model, prompt, cwd, timeout, write=False, **metadata):  # `run` is read per call, so it stays patchable
    return worker_usage.codex(run, exe, model, prompt, cwd, timeout, write, **metadata)
def _opencode(exe, model, prompt, cwd, timeout, write=False, **metadata):
    return worker_usage.opencode(run, exe, model, prompt, cwd, timeout, write, **metadata)
def _claude(exe, model, prompt, cwd, timeout, write=False, **metadata):
    return worker_usage.claude(run, exe, model, prompt, cwd, timeout, write, **metadata)
# write=True only in delegate's isolated copy (delegate/sandbox.py). claude: clean context, no project hooks, no parent session id.
ADAPTERS = {'codex': _codex, 'opencode': _opencode,
            'agy': lambda exe, model, prompt, cwd, timeout, write=False, **metadata: run(
                [exe, '--disable-slash-commands', *['--mode', 'accept-edits'][:2 * write], '--model', model, '-p', prompt], cwd=cwd, timeout=timeout, **metadata),
            'claude': _claude,
            'ollama': lambda exe, model, prompt, cwd, timeout, write=False, **metadata: run([exe, 'run', model, prompt], cwd=cwd, timeout=timeout, **metadata)}
def call(worker: str, prompt: str, role: str = '-', cwd: str | None = None, judge=None, write: bool = False) -> Result:  # judge(text) -> check
    row = next(r for r in catalog() if r['worker'] == worker)
    model, harness = row['id'], row['harness']
    if harness != 'ollama' and (found := secret_law.scan_text(prompt, pathlib.Path('prompt'))):
        result = Result(worker, model, 'secret-blocked', f'blocked outbound secret: {found[0]}', 0.0)
        record(result, role)
        return result
    start, usage = time.monotonic(), []
    session, peak = '', 0

    def observe(ctx: int) -> None:
        nonlocal peak
        peak = max(peak, ctx)

    if harness not in ADAPTERS:
        code, text = 127, f'{harness} is a host harness, not callable from here'
    elif exe := find(harness):
        metadata = dict(worker=worker, pool=row['pool'], harness=harness, vendor=row.get('vendor', '')) if row.get('pool') else {}
        session = next((value for key in SESSION_ENV
                        if re.fullmatch(r'[A-Za-z0-9_-]+', value := os.environ.get(key, ''))), '')
        if session and harness in ('opencode', 'claude'):
            metadata['observe'] = observe
        code, text, *usage = ADAPTERS[harness](exe, model, prompt, cwd or str(ROOT), deadline(worker, role, write), write, **metadata)
    else:
        code, text = 127, f'{harness} not found (${PLACES[harness][0]}, PATH, app place)'
    status, text = classify(code, text), text.strip()
    if harness == 'codex' and code and status == 'unknown':
        status = 'exit'
    result = Result(worker, model, status, text, round(time.monotonic() - start, 1), *usage)
    if result.status != 'busy':
        record(result, role, judge(result.text) if judge and result.status == 'ok' else '', session, peak)
    return result
def record(result: Result, role: str = '-', check: str = '', session: str = '', peak: int = 0) -> None:
    ok, s = result.status == 'ok', result.status
    check = check or (('-' if result.text.strip() else 'empty') if ok else 'timeout' if s == 'timeout' else 'infra')
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        reason = '' if ok else result.text.replace('\t', ' ').replace('\n', ' ').replace('\r', ' ')[-160:]
        tokens, cached = (str(result.tokens), str(result.cached_tokens)) if result.tokens > 0 else ('-', '-')
        with LOG.open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(f'{time.strftime("%Y-%m-%dT%H:%M")}\t{result.worker}\t{result.model}\t{role}\t{s}\t{result.seconds}\t{reason}\t{check}\t{tokens}\t{cached}\n')
        if session:
            with LOG.with_name('worker-context.tsv').open('a', encoding='utf-8', newline='\n') as fh:
                fh.write(f'{session}\t{peak or "-"}\n')
    except OSError:
        pass
def tally(window_hours: float | None = None, *, now: datetime.datetime | str | None = None) -> dict[str, tuple[int, float, float]]:
    """Calls, success rate and median successful duration. Naive stamps use the log's local time."""
    if window_hours is not None:
        now = datetime.datetime.fromisoformat(now) if isinstance(now, str) else now
        end = (datetime.datetime.now() if now is None else now).timestamp()
        start = end - window_hours * 3600
    seen: dict = {}
    for f in calls():
        if window_hours is not None:
            try: stamp = datetime.datetime.fromisoformat(f[0]).timestamp()
            except ValueError: continue
            if not start <= stamp <= end: continue
        seen.setdefault(f[1], []).append((f[4], float(f[5])))
    return {w: (len(c), sum(s == 'ok' for s, _ in c) / len(c), statistics.median([t for s, t in c if s == 'ok'] or [0])) for w, c in seen.items()}
def effective_stats(worker: str, *, now: datetime.datetime | str | None = None) -> tuple[int, float, float]:
    recent = tally(RECENT_HOURS, now=now).get(worker)
    return recent if recent and recent[0] >= MIN_RECENT_CALLS else tally().get(worker, (0, 0.0, 0))
OFFERS = {'agy': ['models'], 'opencode': ['models'], 'ollama': ['list'], 'codex': ['debug', 'models']}
def _ids(text: str) -> set:
    try: return {m['slug'] for m in json.JSONDecoder().raw_decode(text.lstrip())[0]['models']}
    except (ValueError, KeyError, TypeError): return set()
def offered(harness: str) -> set | None:
    if harness not in OFFERS or not (exe := find(harness)): return None
    code, text, _ = worker_guard.spawn([exe, *OFFERS[harness]], timeout=60)
    if harness == 'codex':  # its two catalogs disagreed within an hour (2026-11-23): union, hidden ids too
        cache = pathlib.Path(os.environ.get('CODEX_HOME', HOME / '.codex')) / 'models_cache.json'
        return (_ids(text) | _ids(cache.read_text(encoding='utf-8') if cache.is_file() else '')) or None
    return {line.split()[0] for line in text.splitlines() if line.strip()} if code == 0 else None
def live(row: dict, offers: dict | None = None) -> str:
    if row['harness'] not in ADAPTERS: return 'host'
    if not (exe := find(row['harness'])): return 'missing'
    code, _ = run([exe, '--help'], timeout=30)
    if code != 0: return f'--help exit {code}'
    offers, h = ({} if offers is None else offers), row['harness']
    have = offers[h] if h in offers else offers.setdefault(h, offered(h))
    return 'ok' if have is None or row['id'] in have else f'{row["id"]} no longer offered'

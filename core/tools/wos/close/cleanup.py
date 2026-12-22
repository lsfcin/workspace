# Session-close deterministic helpers: zero-token plan diff calibration and orphan/temp cleanup.
import argparse
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import suppress
from csv import Error as CSVError

TOOLS = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOOLS / 'delegate'), str(TOOLS)]
from plan_ops import current_session_id  # noqa: E402
from plan_render import format_quota_thermometer  # noqa: E402
from pool import load_pools  # noqa: E402

DAY = 86_400
EVIDENCE = re.compile(r'cited|research|audit|bench|evidence|verification', re.I)
TEMP_DRAFTS = ('*.tmp', '*.partial', '*~', '.*.swp')


def plan_diff(root: pathlib.Path, session: str = '') -> None:
    """Run deterministic plan diff & calibration if ask supports it; never fail roundup."""
    ask_path = root / 'core/tools/delegate/ask'
    if not ask_path.is_file():
        return
    # Roundup's lock lookup can default to a registered ancestor. Only its CLI option is explicit.
    if pathlib.Path(sys.argv[0]).resolve() == TOOLS / 'wos/roundup':
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument('--session')
        session = parser.parse_known_args()[0].session
    try:
        done = subprocess.run(
            [sys.executable, str(ask_path), 'plan', '--diff', '--apply-calibration'],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15,
            env=dict(os.environ, WOS_SESSION_ID=session) if session else None,
        )
    except (OSError, subprocess.SubprocessError):
        return
    summary, separator, table = done.stdout.strip().partition('\n\n| ')
    if done.returncode != 0 or not (lines := [line for line in summary.splitlines() if line.strip()][:12]):
        return
    print('[Plan diff]', *lines, sep='\n')
    if separator:
        print('\n| ' + table)
    try:
        import soaking
        line_count = len(lines) + (len(table.splitlines()) if separator else 0)
        soaking.record_fire('plan-diff', session or current_session_id() or '-', kind='fire', detail=f'{line_count}L', repo=root)
    except (ImportError, OSError, ValueError):
        pass


def _summarize_prune(result) -> str:
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, (tuple, list)) and result and any(bool(x) for x in result):
        count = result[0]
        extra = f' ({result[1]} B)' if len(result) > 1 and result[1] else ''
        return f'pruned {count} temp/agent files{extra}'
    if isinstance(result, dict) and any(result.values()):
        items = ', '.join(f'{k}={v}' for k, v in result.items() if v)
        return f'pruned {items}'
    if isinstance(result, int) and result > 0:
        return f'pruned {result} temp/agent files'
    return ''


def _draft_references(root, names, now):
    options = dict(cwd=root, capture_output=True, timeout=15)
    tracked = subprocess.run(['git', 'ls-files', '-z'], check=True, **options).stdout.split(b'\0')
    protected = {pathlib.PurePosixPath(os.fsdecode(p)).name for p in tracked}
    patterns = {name: os.fsencode(name) for name in names - protected}
    if patterns:
        result = subprocess.run(['git', 'grep', '-hIF', '-f', '-'], **options,
                                input=b'\n'.join(sorted(patterns.values())) + b'\n')
        if result.returncode != 1:
            result.check_returncode()
        protected.update(name for name, pattern in patterns.items() if pattern in result.stdout)
    delegate = root / 'outputs/delegate'
    if patterns and not delegate.is_symlink() and delegate.exists():
        for review in delegate.iterdir():
            try:
                info = review.lstat()
                if review.suffix == '.md' and stat.S_ISREG(info.st_mode) and now - info.st_mtime <= 14 * DAY:
                    data = review.read_bytes()
                    protected.update(name for name, pattern in patterns.items() if pattern in data)
            except FileNotFoundError:
                continue
    return protected


def _draft_identity(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size


def _draft_digest(path, info):
    flags = os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        if _draft_identity(os.fstat(stream.fileno())) != _draft_identity(info):
            return None
        return hashlib.sha256(stream.read(info.st_size + 1)).hexdigest()


def _quarantine(drafts, candidates, now):
    if not candidates:
        return 0
    quarantine = drafts / '.quarantine'
    date = quarantine / time.strftime('%Y-%m-%d', time.gmtime(now))
    if quarantine.is_symlink() or date.is_symlink():
        raise OSError('quarantine directory is a symlink')
    date.mkdir(parents=True, exist_ok=True)
    batch = pathlib.Path(tempfile.mkdtemp(dir=date))
    files = batch / 'files'
    files.mkdir()
    # Write the restore paths and hashes before moving anything, including on an interrupted run.
    manifest = [{'original': path.relative_to(drafts.parent.parent).as_posix(),
                 'stored': f'files/{path.name}', 'sha256': digest}
                for path, _, digest in candidates]
    manifest_path = batch / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
    moved = []
    for (path, info, _), entry in zip(candidates, manifest):
        with suppress(OSError):
            if _draft_identity(path.lstat()) == _draft_identity(info):
                path.rename(files / path.name)
                moved.append(entry)
    if len(moved) < len(manifest):
        with suppress(OSError):
            updated = batch / 'manifest.tmp'
            updated.write_text(json.dumps(moved, indent=2) + '\n', encoding='utf-8', newline='\n')
            updated.replace(manifest_path)
    return len(moved)


def drafts_sweep(root: pathlib.Path, now: float | None = None) -> list[str]:
    """Sweep top-level scratch drafts and return up to five cleanup report lines."""
    now = time.time() if now is None else now
    drafts = root / 'outputs/.drafts'
    if (root / 'outputs').is_symlink() or drafts.is_symlink() or not drafts.is_dir():
        return []
    try:
        entries = []
        for path in sorted(drafts.iterdir()):
            with suppress(FileNotFoundError):
                info = path.lstat()
                if path.name != '.quarantine' and now - info.st_mtime > DAY:
                    entries.append((path, info))
        names = {p.name for p, info in entries if stat.S_ISREG(info.st_mode) and '\n' not in p.name}
        protected = _draft_references(root, names, now) if names else set()
    except (OSError, subprocess.SubprocessError):
        return ['draft sweep skipped (could not verify references)']

    reports, eligible = [], []
    for path, info in entries:
        if stat.S_ISDIR(info.st_mode):
            reports.append(f'{path.name!r} (directory)')
        if not stat.S_ISREG(info.st_mode):
            continue
        if path.name not in names or path.name in protected or info.st_size > 5_000_000 or EVIDENCE.search(path.name):
            reports.append(f'{path.name!r} (protected draft)')
            continue
        with suppress(OSError):
            if digest := _draft_digest(path, info):
                eligible.append((path, info, digest))
    counts = Counter(digest for _, _, digest in eligible)
    removed, old = 0, []
    for path, info, digest in eligible:
        if counts[digest] > 1 and info.st_size:
            reports.append(f'{path.name!r} (duplicate draft)')
        elif not info.st_size or any(path.match(pattern) for pattern in TEMP_DRAFTS):
            with suppress(OSError):
                if _draft_identity(path.lstat()) == _draft_identity(info):
                    path.unlink()
                    removed += 1
        elif now - info.st_mtime > 14 * DAY:
            old.append((path, info, digest))
    try:
        moved = _quarantine(drafts, old, now)
    except OSError:
        moved = 0
        reports.insert(0, 'draft quarantine unavailable')
    summary = [f'drafts: deleted {removed}, quarantined {moved}'] if removed or moved else []
    return summary + [f'draft review: {item}' for item in reports[:5 - len(summary)]]


def cleanup(root: pathlib.Path, session: str = '') -> None:
    """Reap orphaned worker PGIDs and sweep stale temp/agent files; never fail roundup."""
    parts = []
    reap_path = root / 'core/tools/wos/session/reap'
    if reap_path.is_file():
        try:
            done = subprocess.run(
                [sys.executable, str(reap_path), '--kill-orphans'],
                cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15,
            )
            out_text = done.stdout.strip()
            if done.returncode == 0 and out_text:
                m = re.search(r'freed (\d+) processes.*?removed (\d+) dead locks', out_text)
                if not m or int(m.group(1)) > 0 or int(m.group(2)) > 0:
                    parts.append(out_text)
                if m and session:
                    with suppress(ImportError, OSError, ValueError):
                        import soaking

                        soaking.record_fire('session-reap', session, kind='roundup',
                                            detail=f'{m[1]} processes, {m[2]} locks', repo=root)
        except (OSError, subprocess.SubprocessError):
            pass
    for prune_path in (root / 'core/hooks/session/session-prune.py',
                       root / 'core/tools/wos/session/session-prune',
                       root / 'core/tools/wos/session/session_prune.py'):
        if not prune_path.is_file():
            continue
        try:
            loader = importlib.machinery.SourceFileLoader('session_prune', str(prune_path))
            spec = importlib.util.spec_from_loader('session_prune', loader)
            if spec is not None:
                mod = importlib.util.module_from_spec(spec)
                loader.exec_module(mod)
                if hasattr(mod, 'sweep'):
                    try:
                        res = mod.sweep(time.time())
                    except TypeError:
                        res = mod.sweep()
                    if summary := _summarize_prune(res):
                        parts.append(summary)
        except Exception:
            pass
        break
    parts.extend(drafts_sweep(root))
    if parts:
        print(f'[Cleanup] {"; ".join(parts)}')
    with suppress(OSError, UnicodeError, KeyError, CSVError):
        if thermometer := format_quota_thermometer(load_pools(root / 'core/state/pools.tsv')):
            print('[Quota]\n\n' + thermometer)

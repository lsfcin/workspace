#!/usr/bin/env python3
# SessionStart — expire local session stores and leftovers. See code/ROADMAP-verify.md W1.
# Markers survive reboot in session_state and need this hook for expiry. System temp can be
# tmpfs: a leak there costs the worker RAM (2026-11-27).
import os
import re
import shutil
import stat
import sys
import time
from contextlib import suppress
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platform_law import WORKSPACE_ROOT, scratch_root, session_state, system_temp  # noqa: E402

SCRATCH_AGE_SECONDS = 86400
MAX_AGE_SECONDS = 2 * SCRATCH_AGE_SECONDS
GEMINI_RECORDS = {'transcript', 'transcripts', 'log', 'logs', 'artifact', 'artifacts',
                  'conversation', 'conversations', 'jsonl', 'ndjson'}
STORES = ('claude_ctx_seen_*', 'claude_ctx_inject_*', 'claude_agy_post_ctx_*', 'claude_agy_post_seen_*',
          'claude_iface_seen_*', 'claude_facades_*', 'claude_cg_reminded_*',
          'claude_nostub_*', 'claude_branch_*', 'claude_ctx_meter_*', 'claude_agent_ctx_*',
          'claude_ctx_compacted_*', 'claude_web_retry_*', 'claude_rtk_compact_*', 'claude_md_lod_seen_*',
          'claude_lod_pending_*', 'dirt_before_*', 'turn_*', 'agy_session_start_*', 'statusline_*',
          'orch_banner_*.txt', 'spend_*')


def _bytes(path, info, device, cutoff, gemini=False):
	"""Check every descendant before dropping a tree, without following symlinks."""
	if info.st_dev != device or info.st_mtime >= cutoff or stat.S_ISSOCK(info.st_mode):
		raise ValueError('mounted, recent or listening entry')
	if gemini and GEMINI_RECORDS.intersection(re.split(r'[._-]+', path.name.casefold())):
		raise ValueError('Gemini record')
	if stat.S_ISDIR(info.st_mode):
		return sum(_bytes(p, p.lstat(), device, cutoff, gemini) for p in path.iterdir())
	return info.st_size if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) else 0


def stale(now: float, path: Path, age: float = MAX_AGE_SECONDS) -> bool:
	"""Check the age and safety of the whole entry without removing it."""
	return _drop(path, now - age, dry_run=True) is not None


def _drop(path: Path, cutoff: float, dry_run: bool, *, gemini=False, allowed=None) -> int | None:
	"""Logical bytes eligible or removed, or None when the entry was skipped."""
	with suppress(OSError, ValueError, RecursionError):
		info = path.lstat()
		size = _bytes(path, info, path.parent.stat().st_dev, cutoff, gemini)
		if allowed is not None and not allowed():
			return None
		current = path.lstat()
		if (current.st_dev, current.st_ino, current.st_ctime_ns) != (info.st_dev, info.st_ino, info.st_ctime_ns):
			return None
		if dry_run:
			return size
		if stat.S_ISDIR(info.st_mode):
			shutil.rmtree(path, ignore_errors=True)
			if os.path.lexists(path):
				return max(0, size - _bytes(path, path.lstat(), info.st_dev, float('inf'), False))
		else:
			path.unlink()
		return size
	return None


def _in_use(path: Path) -> bool:
	return stat.S_ISSOCK(path.lstat().st_mode) or (
		path.is_dir() and any(stat.S_ISSOCK(c.lstat().st_mode) for c in path.iterdir()))


def leftovers(temp: Path, uid: int) -> list:
	"""Temp entries of this user that nothing listens on: the top level, pytest's numbered folders
	(their parent is touched every run), and each Claude session's scratchpad (claude-<uid>/<p>/<s>)."""
	found = [*_children(temp, temp), *temp.glob('pytest-of-*/pytest-[0-9]*'), *temp.glob(f'claude-{uid}/*/*')]
	mine = []
	for path in found:
		with suppress(OSError):
			if (_inside(path.parent, temp) and path.lstat().st_uid == uid
					and not path.is_symlink() and not _in_use(path)):
				mine.append(path)
	return mine


def _inside(folder: Path, base: Path) -> bool:
	with suppress(OSError, RuntimeError):
		return folder.resolve() == base.resolve() / folder.relative_to(base)
	return False


def _children(folder: Path, base: Path) -> list[Path]:
	with suppress(OSError, RuntimeError):
		if _inside(folder, base):
			return sorted(folder.iterdir())
	return []


def _unused_release(path: Path, current: Path) -> bool:
	with suppress(OSError, RuntimeError):
		target = current.resolve(strict=True)
		direct = Path(os.path.abspath(current.parent.resolve() / current.readlink()))
		return direct == target and target.is_dir() and path.resolve() not in (target, *target.parents)
	return False


def _sweep_agent_files(home: Path, state_dir: Path, drop) -> None:
	day = SCRATCH_AGE_SECONDS
	for name in ('app-server-daemon', 'standalone'):
		package = home / '.codex/packages' / name
		current = package / 'current'
		for path in _children(package / 'releases', home):
			if (path.name != 'current' and path.is_dir() and not path.is_symlink()
					and _unused_release(path, current)):
				drop(path, day, allowed=lambda: _unused_release(path, current))
	for base, folder, pattern, age in (
			(home, '.cache/codex-runtimes', 'codex-runtime-install-*', day),
			(home, '.claude/jobs', '*', 7 * day),
			(state_dir, 'plans', '*.json', 14 * day)):
		for path in _children(base / folder, base):
			if path.is_symlink() or not path.match(pattern):
				continue
			if (folder != 'plans' or path.is_file()) and (age != day or path.is_dir()):
				drop(path, age)
	for entry in _children(home / '.gemini/antigravity-cli/brain', home):
		scratch = entry / 'scratch'
		if not _inside(scratch, home) or not scratch.is_dir() or drop(scratch, 7 * day, gemini=True):
			continue
		for path in _children(scratch, home):
			if not path.is_symlink():
				drop(path, 7 * day, gemini=True)


def _reaper():
	path = str(WORKSPACE_ROOT / 'core/tools/wos/session/reap')
	spec = spec_from_loader('session_reap', SourceFileLoader('session_reap', path))
	module = module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


def sweep(now: float, temp: Path = None, *, home: Path = None, state_dir: Path = None,
		  reap=False, dry_run=False, report=None) -> int:
	"""Return logical bytes swept or eligible. Call report(path, bytes) for each entry."""
	home = Path.home() if home is None else Path(home)
	state_dir = session_state('any').parent if state_dir is None else Path(state_dir)
	removed, covered = 0, set()

	def drop(path, age, **options):
		nonlocal removed
		if path in covered or any(parent in covered for parent in path.parents):
			return False
		size = _drop(path, now - age, dry_run, **options)
		if size is None:
			return False
		removed += size
		if dry_run:
			covered.add(path)
		if report is not None:
			report(path, size)
		return True

	uid = os.getuid() if hasattr(os, 'getuid') else -1
	scratch = scratch_root()
	candidates = [child for root in {scratch, scratch_root(tree=True)} for child in _children(root, root)]
	candidates += _children(scratch / 'wos-lod', scratch)
	candidates += leftovers(Path(temp or system_temp()), uid)
	for path in sorted(set(candidates)):
		if path.name != 'wos-lod':
			drop(path, SCRATCH_AGE_SECONDS)
	for store in _children(state_dir, state_dir):
		if any(store.match(pattern) for pattern in STORES):
			drop(store, MAX_AGE_SECONDS)
	_sweep_agent_files(home, state_dir, drop)
	if reap or (state_dir / 'active_workers').is_dir():
		try:
			reaper = _reaper()
			if reap and not dry_run:
				removed += reaper.reap_orphans(state_dir)[3]
			else:
				removed += reaper.prune_dead_locks(state_dir, dry_run=dry_run, report=report)[1]
		except Exception:
			pass
	return removed


def main() -> int:
	"""A cleanup failure must never block SessionStart."""
	try:
		sweep(time.time())
	except Exception:
		pass
	return 0


if __name__ == '__main__':
	sys.exit(main())

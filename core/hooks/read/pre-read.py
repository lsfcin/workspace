#!/usr/bin/env python3
# PreToolUse: Read — block a source read while its interface stub is current.
# Current stub: hard block (exit 2), the stub must be read first. Stale: warn and allow.
#
# Ported out of shell 2026-09-02, the last bash on the hot read path. It spent FIVE subprocesses
# per Read — `run --python`, two `python -c` JSON parses, and on the blocking branch a query each to
# context-tracker, feature_law and context-gate — to answer one mtime comparison between two files.
# Every one of them is an import here. Being shell is also what kept the stub map out of Python until
# stubs.GATE_ON: the four states this gate ranks lived in a `case` no Python caller could ask, so the
# CONTEXT.md gate could not know a stub was about to block the same Read.
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feature_law  # noqa: E402
from chain import EXEMPT_NAMES, interface_state, prerequisites  # noqa: E402
from code_lod import record_lod_event, source_from_lod, write_code_lod  # noqa: E402
from file_law import is_code_file  # noqa: E402
from hook_input import (  # noqa: E402
	announced,
	capability,
	consume_lod_pending,
	is_bounded_read,
	is_subagent,
	load_iface_seen,
	load_seen,
	mark_iface_seen,
	mark_lod_pending,
	parse_stdin,
)
from platform_law import WORKSPACE_ROOT  # noqa: E402


def codegraph_root(target: Path) -> Path | None:
	"""The nearest ancestor holding a `.codegraph` index, or None.

	WORKSPACE_ROOT, not a spelled path. Until 2026-08-30 the shell condition matched one machine's
	absolute code/ directory, which no other clone has — and it was STILL broken here on 2026-09-02,
	because that root came from a `cd` (`/c/Users/...` in MSYS) while the payload carries
	`C:\\Users\\...`, so the glob could not match on a Windows clone either. Asked of pathlib now.

	`is_code_file` rather than a suffix list of its own: it is the one definition of what code is,
	and it already answers no for a generated stub, which is the only exclusion the shell `case`
	really encoded.
	"""
	if not target.is_relative_to(WORKSPACE_ROOT / 'code') or not is_code_file(target):
		return None
	for directory in target.parents:
		if (directory / '.codegraph').is_dir():
			return directory
		if directory == WORKSPACE_ROOT:
			break
	return None


def remind(session_id: str, target: Path, state: str, iface: Path | None) -> None:
	"""What a read that is going THROUGH still has to say. Never reached on the blocking branch.

	The codegraph suggestion used to sit at the foot of the shell script, reachable on exactly one
	path — a source whose stub was stale — because every other state returned before it. Its own
	comment says "one-time per project per session", which describes a hook that fires for the
	PROJECT, so it fires on every read this gate allows. It is not emitted on the blocking branch:
	the harness shows stderr there and a reminder that marked itself said on a turn nobody saw it is
	the same defect one layer down.
	"""
	if state == 'absent' and not announced(session_id, 'nostub', str(target)):
		print(f'ℹ️ NO INTERFACE — {target} (run: core/run hooks/stubgen/stubs.py {target})')
	elif state == 'stale':
		print(f'⚠️ INTERFACE STALE: {iface} — reading source; save to regenerate.')

	root = codegraph_root(target)
	if root is not None and not announced(session_id, 'cg_reminded', str(root)):
		print(f'💡 codegraph indexed: codegraph explore "<question>" {root} | query "<symbol>" {root}')


def main() -> int:
	# THE LAW IS ASKED AT THE TOP NOW, and the reason it was not is a cost this port deleted. In
	# shell the question meant `sh run hooks/feature_law.py --enabled …` — a whole subprocess on a
	# hook that fires on every Read — so it was pushed down onto the rare branch about to block. In
	# Python it is an import and two small file reads. A switch consulted only where a gate happens
	# to block is also a switch nothing can observe: test_the_wired_gates_actually_consult_the_law
	# drives each wired hook with a payload and this arm was the one it could not see.
	if not feature_law.is_enabled('interface-first-reads'):
		return 0
	raw, tool, tool_input, session_id, _ = parse_stdin()
	# Subagents are handed an explicit target and exempt from read gates by design (AD-13).
	if is_subagent(raw):
		return 0
	# A read, by capability — the `file_path` check below is what keeps a directory-wide search out.
	if capability(tool, tool_input) != 'read':
		return 0
	raw = str(tool_input.get('file_path', ''))
	if not raw:
		return 0
	try:
		target = Path(raw).resolve()
	except OSError:
		return 0
	if target.parent.name == 'wos-lod':
		if target.name.endswith('.summary.py') and (info := source_from_lod(target)) and info[0] == 'summary':
			orig = info[1]
			try:
				orig_sz = orig.stat().st_size if orig.is_file() else 0
				srv_sz = target.stat().st_size if target.is_file() else 0
			except OSError:
				orig_sz, srv_sz = 0, 0
			record_lod_event(session_id, 'code', 'summary', orig, orig_sz, srv_sz)
		return 0
	if is_bounded_read(tool_input):
		consume_lod_pending(session_id, str(target))
		_, b_iface = interface_state(target)
		if b_iface is not None and str(b_iface) in load_iface_seen(session_id):
			try:
				orig_sz = target.stat().st_size if target.is_file() else 0
			except OSError:
				orig_sz = 0
			record_lod_event(session_id, 'code', 'slice', target, orig_sz, 0)
		return 0

	# A facade IS its own interface, and a type carrying no interface convention has nothing to say.
	# Both are `none`, and silence is correct for both.
	state, iface = interface_state(target)
	if state == 'none':
		return 0
	try:
		orig_sz = target.stat().st_size if target.is_file() else 0
	except OSError:
		orig_sz = 0
	if str(iface) in load_iface_seen(session_id):
		consume_lod_pending(session_id, str(target))
		record_lod_event(session_id, 'code', 'full', target, orig_sz, orig_sz)
		remind(session_id, target, state, iface)
		return 0

	if state == 'current':
		gate_context = (feature_law.is_enabled('context-chain')
		                and feature_law.setting('context-chain-scope', 'full') == 'full')
		needed = prerequisites(target, load_seen(session_id), load_iface_seen(session_id),
		                       True, gate_context=gate_context)
		missing_ctx = [p for p in needed if p.name in EXEMPT_NAMES]
		if missing_ctx or os.environ.get('WOS_NO_READ_REWRITE') == '1':
			print(f'⛔ READ INTERFACE FIRST — {target}: read in 1 batch, then retry:', file=sys.stderr)
			for path in needed:
				note = '' if path.name in EXEMPT_NAMES else ' (interface)'
				print(f'   {path}{note}', file=sys.stderr)
			return 2
		lod = write_code_lod(target, iface, state)
		if lod is None:
			return 0
		lod_iface, lod_summary = lod
		mark_iface_seen(session_id, str(iface))
		mark_lod_pending(session_id, str(target))
		record_lod_event(session_id, 'code', 'interface', target, orig_sz, lod_iface.stat().st_size)
		levels = 'summary/slice/full' if lod_summary else 'slice/full'
		note = f'LOD: interface of {target.name} — see footer for {levels}.'
		if (root := codegraph_root(target)) is not None and not announced(session_id, 'cg_reminded', str(root)):
			note += f' 💡 codegraph indexed: codegraph explore "<question>" {root} | query "<symbol>" {root}'
		print(json.dumps({
			'hookSpecificOutput': {
				'hookEventName': 'PreToolUse',
				'updatedInput': {**tool_input, 'file_path': str(lod_iface)},
				'additionalContext': note,
			}
		}))
		return 0

	if target.suffix == '.py' and os.environ.get('WOS_NO_READ_REWRITE') != '1':
		lod = write_code_lod(target, iface, state)
		if lod is not None:
			lod_iface, lod_summary = lod
			mark_iface_seen(session_id, str(iface))
			mark_lod_pending(session_id, str(target))
			record_lod_event(session_id, 'code', 'interface', target, orig_sz, lod_iface.stat().st_size)
			notes: list[str] = []
			if state == 'absent' and not announced(session_id, 'nostub', str(target)):
				notes.append(f'ℹ️ NO INTERFACE — {target} (run: core/run hooks/stubgen/stubs.py {target})')
			elif state == 'stale':
				notes.append(f'⚠️ INTERFACE STALE: {iface} — reading AST interface; save to regenerate.')
			levels = 'summary/slice/full' if lod_summary else 'slice/full'
			notes.append(f'LOD: interface (AST) of {target.name} — see footer for {levels}.')
			if (root := codegraph_root(target)) is not None and not announced(session_id, 'cg_reminded', str(root)):
				notes.append(f'💡 codegraph indexed: codegraph explore "<question>" {root} | query "<symbol>" {root}')
			print(json.dumps({
				'hookSpecificOutput': {
					'hookEventName': 'PreToolUse',
					'updatedInput': {**tool_input, 'file_path': str(lod_iface)},
					'additionalContext': ' '.join(notes),
				}
			}))
			return 0

	remind(session_id, target, state, iface)
	return 0


sys.exit(main())

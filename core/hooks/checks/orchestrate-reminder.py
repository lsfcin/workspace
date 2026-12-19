#!/usr/bin/env python3
# PreToolUse delegation banner and PostToolUse inline-call reminders.
#
# WHY. A session that reads and edits everything itself burns the main context the orchestrate skill exists
# to protect. Counted per session in session_state; spoken ONLY at 12 and 24, so it never turns into noise.
import json
import re
import runpy
import shlex
import sys
from itertools import groupby
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import feature_law  # noqa: E402
from hook_input import capability, command_only, parse_stdin  # noqa: E402
from platform_law import WORKSPACE_ROOT, locked, session_state  # noqa: E402

THRESHOLDS = (12, 24)
REMINDER = ('[orchestrate-reminder] {n} inline tool calls in this session — delegate multi-file reads/edits instead of '
         'burning main context: core/run tools/delegate/ask run --task "<goal>" --role coder')


def bump(session_id: str) -> int:
	"""Add one to this session's inline-call counter and return the new count."""
	path = session_state(f'orch_inline_{session_id or "unknown"}.txt')
	try:
		count = int(path.read_text(encoding='utf-8').strip() or 0) + 1
	except (OSError, ValueError):
		count = 1
	path.write_text(f'{count}\n', encoding='utf-8', newline='\n')
	return count


def ask_call(command: str, cwd: str, plan_gate: dict) -> tuple[str, str] | None:
	"""Find a worker-launching ask invocation and its optional saved plan and step IDs."""
	separators = ';&|()\n'
	lexer = shlex.shlex(command_only(command), posix=True, punctuation_chars=separators)
	lexer.whitespace, lexer.whitespace_split = ' \t\r', True
	for separator, group in groupby(lexer, lambda word: bool(word) and all(c in separators for c in word)):
		if separator:
			continue
		args = list(group)
		while args and re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', args[0]):
			args.pop(0)
		if not args:
			continue
		if re.fullmatch(r'(?:sh|bash|python[\d.]*)', Path(args[0]).name):
			args = args[1:]
			while args and args[0] in ('-I', '-u', '-B'):
				args.pop(0)
		if args and ('/' + args[0].replace('\\', '/')).endswith('/core/run'):
			args = args[1:]
		if len(args) < 2 or not plan_gate['_is_ask_target'](args[0]):
			continue
		action, opts = args[1], args[2:]
		nonlaunch = plan_gate['EXEMPT_FLAGS'] | {'--dry-run', '--emit', '--validate'}
		if nonlaunch.intersection(args[1:]):
			continue
		if action != 'run':
			if action not in plan_gate['EXEMPT_SUBCMDS']:
				legacy = iter(args[1:])
				for arg in legacy:
					if arg in ('--out', '--only', '--role'):
						next(legacy, None)
					elif arg == '-' or (not arg.startswith('-') and (Path(cwd) / arg).is_file()):
						return '', ''
			continue
		if any(arg == '--task' or arg.startswith('--task=') for arg in opts):
			return '', ''
		if 1 <= len(opts) <= 2 and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]*', arg) for arg in opts):
			return opts[0], opts[1] if len(opts) == 2 else ''
	return None


def active_step(plan_gate: dict, session_id: str, plan_id: str, step_id: str) -> tuple[str, dict] | None:
	"""Use the plan gate's saved-plan scope, with an explicit run target taking precedence."""
	state = plan_gate['_state_dir']()
	plans = [plan for plan in plan_gate['_valid_plans'](state)
	         if (not plan_id or plan['plan_id'] == plan_id) and plan_gate['_is_current'](plan, session_id)]
	if not plans:
		return None
	from plan_ops import completed, current_attempt

	runs = plan_gate['_load_runs'](state)
	for plan in plans:
		rows = [row for row in runs if row.get('plan_id') == plan['plan_id'] and row.get('status') != 'busy']
		done = completed(rows)
		pending = [step for step in plan['steps'] if isinstance(step, dict) and step.get('kind', 'worker') == 'worker'
		           and isinstance(step.get('id'), str) and step['id'] and step['id'] not in done
		           and isinstance(step.get('route'), str) and step['route'] not in ('', '-')]
		ready = [step for step in pending if set(step.get('depends_on', ())) <= done]
		if not plan_id and ready:
			return plan['plan_id'], ready[0]
		for step in ready:
			if step_id:
				if step['id'] == step_id:
					return plan['plan_id'], step
			elif not any(current_attempt(step, row) for row in rows):
				return plan['plan_id'], step
	return None


def mark_banner(session_id: str, plan_id: str, step_id: str, band: str) -> bool:
	"""Claim a change in the displayed plan, step or band before emitting it."""
	marker = session_state(f'orch_banner_{session_id}.txt')
	value = json.dumps([plan_id, step_id, band]) + '\n'
	with locked(session_state('orch_banner.lock')):
		try:
			previous = marker.read_text(encoding='utf-8')
		except (FileNotFoundError, UnicodeError):
			previous = ''
		if previous == value:
			return False
		marker.write_text(value, encoding='utf-8', newline='\n')
	return True


def banner(raw: dict, cap: str, tool_input: dict, session_id: str, cwd: str) -> str:
	if cap not in ('shell', 'subagent') or not re.fullmatch(r'[A-Za-z0-9_-]+', session_id):
		return ''
	command = str(tool_input.get('command') or tool_input.get('cmd') or '')
	if cap == 'shell' and 'delegate/ask' not in command.replace('\\', '/'):
		return ''
	try:
		plan_gate = runpy.run_path(str(HERE / 'plan-gate.py'))
		target = ask_call(command, str(tool_input.get('workdir') or cwd), plan_gate) if cap == 'shell' else ('', '')
		if target is None:
			return ''
		tools = WORKSPACE_ROOT / 'core/tools'
		sys.path[:0] = [str(tools / 'delegate'), str(tools), str(HERE.parent / 'session')]
		if selected := active_step(plan_gate, session_id, *target):
			from plan_render import context_band, format_run_strip

			plan_id, step = selected
			band = context_band(raw, session_id, cwd) or 'unknown'
			strip = format_run_strip(plan_id, step, context_band=band)
			if mark_banner(session_id, plan_id, step['id'], band):
				return f'[orchestrate-reminder] {strip}'
	except (ImportError, KeyError, OSError, TypeError, ValueError):
		pass  # This gate only advises, including when saved state is unreadable.
	return ''


def main() -> int:
	if not feature_law.is_enabled('orchestrate-reminder'):
		return 0
	raw, tool, tool_input, session_id, cwd = parse_stdin()
	event = str(raw.get('hook_event_name') or raw.get('hookEventName') or 'PreToolUse')
	cap = capability(tool, tool_input)
	message = ''
	if event in ('PostToolUse', 'PostToolUseFailure'):
		if cap in ('shell', 'read', 'write') and (count := bump(session_id)) in THRESHOLDS:
			message = REMINDER.format(n=count)
	else:
		message = banner(raw, cap, tool_input, session_id, cwd)
	if message:
		print(json.dumps({'hookSpecificOutput': {'hookEventName': event,
		                                         'additionalContext': message}}))
	return 0


if __name__ == '__main__':
	sys.exit(main())

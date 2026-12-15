#!/usr/bin/env python3
# PreToolUse (shell, other) — block subagents and delegate/ask without an active ask plan or waiver.
import csv
import json
import os
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feature_law  # noqa: E402
from hook_input import capability, command_only, parse_stdin  # noqa: E402
from platform_law import WORKSPACE_ROOT, session_state  # noqa: E402

SUBAGENT_TOOLS = {'agent', 'task', 'invoke_subagent', 'spawn_agent', 'run_workflow'}
EXEMPT_SUBCMDS = {'plan', 'run'}
EXEMPT_FLAGS = {'--list', '--check', '--quota', '--score', '--rate', '--waive', '--help', '-h'}


def _state_dir() -> Path:
	return Path(os.environ.get('WOS_DELEGATE_STATE') or os.environ.get('WOS_SESSION_STATE')
	            or (WORKSPACE_ROOT / 'core' / 'state'))


def _is_ask_target(arg: str) -> bool:
	norm = arg.replace('\\', '/')
	return norm == 'delegate/ask' or norm.endswith('/delegate/ask')


def _gated_ask(command: str) -> bool:
	"""True when a shell command invokes delegate/ask outside plan/run/inspection/waive."""
	cleaned = command_only(command)
	try:
		lexer = shlex.shlex(cleaned, posix=True, punctuation_chars=';&|()\n')
		lexer.whitespace, lexer.whitespace_split = ' \t\r', True
		tokens = list(lexer)
	except ValueError:
		tokens = cleaned.split()
	segment: list[str] = []
	for tok in [*tokens, ';']:
		if tok in (';', '&&', '||', '|', '\n', '&'):
			for idx, arg in enumerate(segment):
				if _is_ask_target(arg):
					rest = segment[idx + 1:]
					if rest and rest[0] in EXEMPT_SUBCMDS:
						break
					if any(a in EXEMPT_FLAGS for a in rest):
						break
					return True
			segment = []
		else:
			segment.append(tok)
	return False


def _gated_target(tool: str, tool_input: dict) -> str:
	"""Return a human label if this call is a subagent or delegate/ask, else ''."""
	cap = capability(tool, tool_input)
	if cap == 'shell':
		cmd = str(tool_input.get('command') or tool_input.get('cmd') or '')
		return 'delegate/ask' if _gated_ask(cmd) else ''
	tool_l = tool.strip().lower()
	if tool_l in SUBAGENT_TOOLS:
		return f'subagent ({tool})'
	if tool_l == 'swarm' and str(tool_input.get('action') or '').strip().lower() == 'add':
		return 'subagent (swarm)'
	return ''


def _load_runs(state: Path) -> list[dict]:
	path = state / 'plan_runs.tsv'
	if not path.is_file():
		return []
	try:
		with path.open(encoding='utf-8') as handle:
			return list(csv.DictReader(handle, delimiter='\t'))
	except OSError:
		return []


def _valid_plans(state: Path) -> list[dict]:
	folder = state / 'plans'
	if not folder.is_dir():
		return []
	plans = []
	for path in sorted(folder.glob('*.json'), reverse=True):
		try:
			data = json.loads(path.read_text(encoding='utf-8'))
		except (OSError, ValueError):
			continue
		if (isinstance(data, dict) and data.get('plan_id') and data.get('created_at')
		        and isinstance(data.get('steps'), list)):
			plans.append(data)
	return plans


def has_active_plan_or_waiver(session_id: str, state: Path) -> bool:
	if session_id and (session_state(f'plan_waiver_{session_id}.txt').is_file()
	                   or (state / f'plan_waiver_{session_id}.txt').is_file()):
		return True
	plans = _valid_plans(state)
	if not plans:
		return False
	runs = _load_runs(state)
	done_by_plan: dict[str, set[str]] = {}
	waived_plans: set[str] = set()
	for row in runs:
		pid, status = row.get('plan_id', ''), row.get('status', '')
		if status in ('ok', 'waived'):
			done_by_plan.setdefault(pid, set()).add(row.get('step_id', ''))
		if status == 'waived':
			waived_plans.add(pid)
	if plans[0]['plan_id'] in waived_plans:
		return True
	for plan in plans:
		done = done_by_plan.get(plan['plan_id'], set())
		if any(isinstance(s, dict) and s.get('id') not in done for s in plan['steps']):
			return True
	return False


def main() -> int:
	if len(sys.argv) >= 2 and sys.argv[1] == '--waive':
		sid = sys.argv[2] if len(sys.argv) > 2 else ''
		if not sid:
			sys.stderr.write('plan-gate --waive requires a session_id\n')
			return 1
		session_state(f'plan_waiver_{sid}.txt').write_text('waived\n', encoding='utf-8', newline='\n')
		print(f'waived: {sid}')
		return 0
	if not feature_law.is_enabled('plan-gate'):
		return 0
	_raw, tool, tool_input, session_id, _cwd = parse_stdin()
	target = _gated_target(tool, tool_input)
	if not target:
		return 0
	if has_active_plan_or_waiver(session_id, _state_dir()):
		return 0
	sys.stderr.write(
		f'⛔ PLAN GATE — {target} blocked without an active ask plan or user waiver.\n'
		'Create a plan first: `core/run tools/delegate/ask plan <spec.json>` '
		'(or ask Lucas for `--waive`).\n'
	)
	return 2


if __name__ == '__main__':
	sys.exit(main())

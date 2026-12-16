#!/usr/bin/env python3
# PostToolUse (shell, read, write) — a non-blocking reminder at the 12th and 24th inline tool call of a session.
#
# WHY. A session that reads and edits everything itself burns the main context the orchestrate skill exists
# to protect. Counted per session in session_state; spoken ONLY at 12 and 24, so it never turns into noise.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feature_law  # noqa: E402
from hook_input import capability, parse_stdin  # noqa: E402
from platform_law import session_state  # noqa: E402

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


def main() -> int:
	if not feature_law.is_enabled('orchestrate-reminder'):
		return 0
	raw, tool, tool_input, session_id, _cwd = parse_stdin()
	if capability(tool, tool_input) == 'other':
		return 0
	count = bump(session_id)
	if count in THRESHOLDS:
		event = str(raw.get('hook_event_name') or 'PostToolUse')
		print(json.dumps({'hookSpecificOutput': {'hookEventName': event,
		                                         'additionalContext': REMINDER.format(n=count)}}))
	return 0


if __name__ == '__main__':
	sys.exit(main())

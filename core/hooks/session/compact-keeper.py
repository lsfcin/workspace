#!/usr/bin/env python3
# PostToolUse, SessionStart — save the state before an autocompaction, and pick the next step up after it.
#
# WHY (Lucas, 2026-12-31): he had to say "you are at 250k and compact at 300k" by hand. The prompt-time meter
# cannot say it: a long run crosses the limit between two prompts. So this measures after shell, read and write calls, against
# the window the harness itself is set to, and speaks twice per compaction (80% and 92%).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import feature_law  # noqa: E402
import transcript  # noqa: E402
from hook_input import parse_stdin, store  # noqa: E402

KIND = 'compact_keep'  # precompact-wipe.py deletes it, so each compaction is announced anew
MARKS = (80, 92)       # percent of the window
PLANS = Path.home() / '.claude' / 'plans'
SETTINGS = Path.home() / '.claude' / 'settings.json'
QUOTA = ('Orchestrating: load /orchestrate again before delegating; one worker per vendor at a time; while a Claude '
         'worker runs, a Claude orchestrator waits for it.')


def window(settings: Path) -> int:
	"""The smallest autoCompactWindow set anywhere in the user's settings; 0 when there is none."""
	found: list[int] = []

	def walk(node) -> None:
		if isinstance(node, dict):
			value = node.get('autoCompactWindow')
			if isinstance(value, int) and value > 0:
				found.append(value)
			for child in node.values():
				walk(child)

	try:
		walk(json.loads(settings.read_text(encoding='utf-8')))
	except (OSError, ValueError):
		return 0
	return min(found, default=0)


def plan(session_id: str, plans: Path) -> str:
	"""The harness names a session's plan after its id."""
	return next((str(p) for p in sorted(plans.glob(f'*{session_id}.md'))), '') if session_id else ''


def before(ctx: int, limit: int, session_id: str, plans: Path) -> str:
	if not limit or not ctx:
		return ''
	mark = max((m for m in MARKS if ctx * 100 >= limit * m), default=0)
	seen = store(session_id, KIND)
	if not mark or (seen / str(mark)).exists():
		return ''
	seen.mkdir(parents=True, exist_ok=True)
	for m in MARKS:
		if m <= mark:
			(seen / str(m)).touch()
	where = plan(session_id, plans) or 'the plan or ROADMAP item of this work'
	return (f'[compact-keeper] {ctx // 1000}k of {limit // 1000}k: autocompaction is near. NOW, before new work: write in '
	        f'{where} what is done, what runs, and the exact NEXT STEP; every request of the user has a line in a ROADMAP; '
	        'commit finished work. Then go on: no need to ask or to stop.')


def after(session_id: str, plans: Path) -> str:
	where = plan(session_id, plans)
	source = f'the last lines of {where}' if where else 'the ROADMAP item of this work'
	return (f'[compact-keeper] The context was just compacted. Take the next step from {source}, not from the summary '
	        f'alone; check git and running tasks first. {QUOTA}')


def main() -> None:
	raw, _, _, session_id, cwd = parse_stdin()
	if not feature_law.is_enabled('compact-keeper'):
		return
	if (raw.get('hook_event_name') or '') == 'SessionStart':
		if raw.get('source') == 'compact':
			print(after(session_id, PLANS))
		return
	path = transcript.find(raw, session_id, cwd)
	if path and (said := before(transcript.last_context(path), window(SETTINGS), session_id, PLANS)):
		print(said)


if __name__ == '__main__':
	try:
		main()
	except Exception:
		pass  # a reminder must never cost a tool call
	sys.exit(0)

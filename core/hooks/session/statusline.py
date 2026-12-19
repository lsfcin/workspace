#!/usr/bin/env python3
# statusLine — the context window as a line that is always on screen, and the trend across it.
#
# WHY THIS EXISTS (/ROADMAP.md § Cost). context-meter.py speaks once per threshold. The
# statusline shows the trend between crossings at a glance.
#
# WHY A STATUSLINE AND NOT ANOTHER HOOK. The harness renders this outside the conversation, so it
# reaches Lucas's eyes without reaching the model's context — the one place in this workspace where
# telling him something costs literally zero tokens. Any hook that printed the same line every turn
# would be paying for the report out of the very budget the report is about.
#
# WHAT IT DRAWS: the bar spans 0 to CTX_HARD, `!` marks CTX_WARN, and the /roundup hint starts at
# CTX_LOUD. The delta is per turn.
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import feature_law  # noqa: E402
import transcript  # noqa: E402
from file_law import load_limits  # noqa: E402
from platform_law import session_state  # noqa: E402

CELLS = 12


def remembered(session_id: str) -> tuple[int, int]:
	"""The last context this session drew, and the step that got it there."""
	try:
		was, step = session_state(f'statusline_{session_id}.txt').read_text(encoding='utf-8').split()
		return int(was), int(step)
	except (OSError, ValueError):
		return 0, 0


def remember(session_id: str, ctx: int, step: int) -> None:
	try:
		session_state(f'statusline_{session_id}.txt').write_text(
			f'{ctx} {step}', encoding='utf-8', newline='\n')
	except OSError:
		pass


def bar(ctx: int, warn: int, limit: int) -> str:
	"""0 to limit in CELLS cells, with WARN marked where it falls. Past limit the bar is full and
	the number beside it is what carries the news — a bar that keeps growing off the end says
	less than one that is visibly maxed.

	WARN IS A DIVIDER BETWEEN CELLS, NOT A CELL. Marking the warn cell overwrote whatever that
	cell was saying, so the bar spent its own resolution on the annotation. A divider adds a
	character instead of consuming one.

	The bar resolves limit/CELLS and no finer, so two readings a few thousand tokens apart draw
	the same — which is true rather than a defect: a few thousand tokens IS the same place. The
	number beside it is the precise half, and the crossing itself is context-meter.py's to say."""
	if not limit:
		return '.' * CELLS
	filled = min(CELLS, round(CELLS * ctx / limit))
	mark = min(CELLS, int(CELLS * warn / limit))
	cells = ['#' if i < filled else '.' for i in range(CELLS)]
	return ''.join(cells[:mark]) + '!' + ''.join(cells[mark:])


def line(ctx: int, step: int, warn: int, loud: int, hard: int = 0) -> str:
	trend = 'flat' if abs(step) < 1000 else f'{step // 1000:+d}k/turn'
	where = ' /roundup' if ctx >= loud else ''
	return f'ctx {ctx // 1000}k [{bar(ctx, warn, hard or loud)}] {trend}{where}'


def main() -> None:
	if not feature_law.is_enabled('statusline'):
		return  # the context meter still announces crossings
	raw = json.loads(sys.stdin.read() or '{}')
	session_id = raw.get('session_id', '')
	path = transcript.find(raw, session_id, raw.get('cwd', ''))
	if not path:
		return
	ctx = transcript.last_context(path)
	if not ctx:
		return
	was, step = remembered(session_id)
	if ctx != was:
		step = ctx - was if was else 0
		remember(session_id, ctx, step)
	limits = load_limits()
	print(line(ctx, step, limits.get('CTX_WARN', 0), limits.get('CTX_LOUD', 0), limits.get('CTX_HARD', 0)))


if __name__ == '__main__':
	try:
		main()
	except Exception:
		pass  # a blank statusline is a missing report; a crashing one is a broken terminal
	sys.exit(0)

#!/usr/bin/env python3
# UserPromptSubmit — announce context and Neon turn thresholds once per session.
#
# The session cannot see its own size, so the decision to hand off is made blind and
# usually made late. This reads the size the API already reported on the last assistant
# turn (including cached input) and announces the thresholds in limits.env.
# Zero model tokens until a threshold is crossed, and it never blocks a prompt.
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # notify.py and transcript.py, beside this

import feature_law  # noqa: E402
import notify  # noqa: E402
import transcript  # noqa: E402
from file_law import load_limits  # noqa: E402
from hook_input import parse_stdin  # noqa: E402
from platform_law import locked, session_state  # noqa: E402

# The meter names /roundup and nothing else. Where the resume prompt lands is the skill's
# business (core/skills/handoff.md → session-owned output); repeating the path here would put
# the same fact in two files and hand the agent a second thing to decide about.


def state_file(session_id: str) -> str:
	return str(session_state(f'claude_ctx_meter_{session_id}.txt'))


def announced(session_id: str) -> int:
	try:
		with open(state_file(session_id), encoding='utf-8') as f:
			return int(f.read().strip() or 0)
	except (OSError, ValueError):
		return 0


def mark(session_id: str, threshold: int) -> None:
	try:
		with open(state_file(session_id), 'w', encoding='utf-8', newline='\n') as f:
			f.write(str(threshold))
	except OSError:
		pass


def compacted_state_file(session_id: str) -> str:
	return str(session_state(f'claude_ctx_compacted_{session_id}.txt'))


def announced_compaction(session_id: str) -> bool:
	try:
		with open(compacted_state_file(session_id), encoding='utf-8') as f:
			return f.read().strip() == '1'
	except (OSError, ValueError):
		return False


def mark_compaction(session_id: str) -> None:
	try:
		with open(compacted_state_file(session_id), 'w', encoding='utf-8', newline='\n') as f:
			f.write('1')
	except OSError:
		pass


def orchestrate_state_file(session_id: str) -> Path:
	return session_state(f'claude_orch_remind_{session_id}.txt')


def maybe_remind_orchestrate(session_id: str, ctx: int = 0) -> str:
	if not feature_law.is_enabled('orchestrate-reminder'):
		return ''
	marker = orchestrate_state_file(session_id)
	if marker.exists():
		return ''
	try:
		marker.write_text('1', encoding='utf-8', newline='\n')
	except OSError:
		return ''
	target = load_limits()['CTX_WARN'] // 1000
	return ('[orchestrate] Multi-file edit, >10 tool calls, heavy search/logs, or >1 '
	        f'independent subtask? Load /orchestrate (target <={target}k, worker <=75k) '
	        'before reading code; skip for <=2-step tasks.')


BAND_ADVICE = {
	'CTX_WARN': (
		'Delegate heavy work or plan a stopping point for /roundup. If nearly done, ignore this.',
		'Delegue o trabalho pesado ou combine um ponto de parada para /roundup. Se falta pouco, termine.',
	),
	'CTX_LOUD': (
		'Delegate remaining heavy work and plan to run /roundup at the next stopping point.',
		'Delegue o trabalho pesado e planeje executar /roundup no próximo ponto de parada.',
	),
	'CTX_HIGH': (
		'Finish the current step and run /roundup before starting another.',
		'Termine a etapa atual e execute /roundup antes de iniciar outra.',
	),
	'CTX_CRITICAL': (
		'Wrap up the current step only if it is nearly done, then run /roundup.',
		'Só conclua a etapa atual se faltar pouco. Em seguida, execute /roundup.',
	),
	'CTX_HARD': (
		'Stop new work and run /roundup now.',
		'Encerre o trabalho e execute /roundup agora.',
	),
}


def message(ctx: int, band: str, threshold: int, window: int | None = None) -> str:
	at = f'{threshold // 1000}k'
	en, pt = BAND_ADVICE[band]
	if window is not None:
		limit = f'{window:,}' if window else 'não disponível'
		label = 'limite' if band == 'CTX_HARD' else 'limiar'
		return f'CONTEXT WINDOW: última entrada {ctx:,} ({label} {at}); janela {limit}. {pt}'
	label = 'hard limit' if band == 'CTX_HARD' else 'threshold'
	return f'CONTEXT WINDOW: {ctx // 1000}k used — {at} {label} reached. {en}'


def turn_state_file(session_id: str, level: str) -> Path:
	return session_state(f'claude_ctx_meter_neon_{level}_{session_id}.txt')


def record_turn_fire(session_id: str, level: str, count: int) -> None:
	try:
		path = Path(os.environ.get('WOS_FIRES_PATH') or session_state('fires.tsv'))
		with locked(path.with_suffix(path.suffix + '.lock')), path.open('a', encoding='utf-8', newline='\n') as handle:
			if not handle.tell():
				handle.write('ts\tfeature\tsession\tkind\tdetail\n')
			stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
			session = ' '.join(session_id.split())
			handle.write(f'{stamp}\tcontext-meter\t{session}\tneon-turn-{level}\t{count}\n')
	except (OSError, ValueError):
		pass


def warn_neon_turns(path: str, raw: dict, session_id: str, limits: dict) -> None:
	warn, hard = limits.get('NEON_TURN_WARN', 0), limits.get('NEON_TURN_HARD', 0)
	if not (warn or hard):
		return
	try:
		if turn_state_file(session_id, 'hard').exists():
			return
	except OSError:
		pass
	count, model = transcript.turn_summary(path)
	model = model or raw.get('model') or os.environ.get('AGY_MODEL') or os.environ.get('WOS_MODEL') or ''
	if 'neon' not in str(model).casefold():
		return
	if hard and count >= hard:
		level, message = 'hard', 'Stop new work and run /roundup now.'
	elif warn and count >= warn:
		level, message = 'warn', 'Delegate or run /roundup before cache reads grow further.'
	else:
		return
	try:
		with turn_state_file(session_id, level).open('x', encoding='utf-8', newline='\n') as handle:
			handle.write(str(count))
	except FileExistsError:
		return
	except OSError:
		pass
	print(f'NEON TURN CAP: {count} turns. {message}')
	record_turn_fire(session_id, level, count)


def main() -> None:
	raw, _tool, _tool_input, session_id, cwd = parse_stdin()
	path = transcript.find(raw, session_id, cwd)
	ctx = transcript.last_context(path) if path else 0
	if reminder := maybe_remind_orchestrate(session_id, ctx):
		print(reminder)
	if not feature_law.is_enabled('context-meter') or not path:
		return  # switched off or no transcript: nothing to measure
	if transcript.is_compacted(path) and not announced_compaction(session_id):
		mark_compaction(session_id)
		print('⚠️ CONTEXTO AUTOCOMPACTADO PELO HARNESS: O histórico anterior foi sumarizado. '
		      'Recomenda-se rodar /roundup e abrir nova sessão para manter a precisão.')
		notify.tell(f'{Path(cwd).name or "workspace"}: sessão foi autocompactada pelo harness. '
		            f'Hora de fechar com /roundup.')
	limits = load_limits()
	warn_neon_turns(path, raw, session_id, limits)
	# A turn can cross several thresholds at once. Only the highest one applies.
	band = max((key for key in BAND_ADVICE if 0 < limits.get(key, 0) <= ctx),
	           key=limits.__getitem__, default=None)
	if band is None:
		return
	crossed = limits[band]
	with locked(session_state('claude_ctx_meter.lock')):
		if crossed <= announced(session_id):
			return
		mark(session_id, crossed)
	window = transcript.context_limit(path)
	native = str(raw.get('model', '')).startswith('gpt-') or bool(window) or Path(path).name.startswith('rollout-')
	print(message(ctx, band, crossed, window if native else None))
	# Share the advice in Portuguese with Lucas through the existing close-offer channel.
	if not native:
		notify.tell(f'{Path(cwd).name or "workspace"}: contexto em {ctx // 1000}k. {BAND_ADVICE[band][1]}')


if __name__ == '__main__':
	try:
		main()
	except Exception:
		pass  # a meter must never cost a prompt
	sys.exit(0)

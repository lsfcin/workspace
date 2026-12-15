#!/usr/bin/env python3
# PreToolUse — point broad searches and reads to the workspace lookup tables.
import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone
from glob import iglob
from itertools import chain, dropwhile, takewhile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feature_law  # noqa: E402
from file_law import load_limits  # noqa: E402
from hook_input import capability, command_only, is_subagent, parse_stdin  # noqa: E402
from platform_law import WORKSPACE_ROOT, is_repo, locked, session_state  # noqa: E402

SEARCH_NOTE = ('Broad workspace search. Try `core/run tools/wos/session/lut.py --lookup <term>`, '
               '`.wos/{sym,doc,map}.tsv`, or `core/run tools/wos/session/state`.')
READ_NOTE = ('Try `.wos/sym.tsv`, `.wos/doc.tsv`, `core/run tools/wos/session/state`, '
             'or read a specific line range.')
SEARCH_VALUES = {'-A', '-B', '-C', '-g', '-m', '-t', '-T', '-j', '--glob', '--iglob', '--type',
                 '--type-not', '--include', '--exclude', '--exclude-dir', '--max-depth', '--threads',
                 '--max-count', '--context', '--before-context', '--after-context', '--ignore-file'}
DUMP_COUNT = re.compile(r'(--(?:lines|bytes)(?:=|$)|-[nc]|(?=-\d))([+-]?\d*)$')


def planning_doc(name: str) -> bool:
	return name in {'ISSUES.md', 'INBOX.md'} or (name.startswith('ROADMAP') and name.endswith('.md'))


def more_lines(path: Path, limit: int) -> bool:
	with path.open(encoding='utf-8', errors='replace') as handle:
		return any(number > limit for number, _ in enumerate(handle, 1))


def read_detail(tool_input: dict, cwd: Path, limit: int) -> str:
	if not (file_path := tool_input.get('file_path')):
		return ''
	path = Path(os.path.abspath(cwd / Path(file_path).expanduser()))
	if (path.name in {'SKILL.md', 'CONTEXT.md', 'SPECS.md'} or {'.wos', 'scratch'}.intersection(path.parts)
	        or '/core/skills/' in path.as_posix() or '/.agents/skills/' in path.as_posix()):
		return ''
	start = tool_input.get('StartLine') or tool_input.get('start_line') or tool_input.get('startLine') or 1
	end = tool_input.get('EndLine') or tool_input.get('end_line') or tool_input.get('endLine')
	span = tool_input.get('limit')
	if span in (None, '') and end is not None:
		span = int(end) - int(start) + 1
	if span not in (None, '') and 0 < int(span) <= limit:
		return ''
	return path.name if planning_doc(path.name) or (path.is_file() and more_lines(path, limit)) else ''


def grep_paths(args: list[str]) -> list[str]:
	"""Discard patterns and option values before testing path operands."""
	paths, explicit_pattern, files = [], False, False
	words = iter(args)
	for word in words:
		if word == '--':
			paths.extend(words)
			break
		option, equals, _ = word.partition('=')
		if option in ('--regexp', '--file') or re.fullmatch(r'-[A-Za-z]*[ef]', option):
			explicit_pattern = True
			if not equals:
				next(words, '')
		elif re.match(r'^-[ef].', word):
			explicit_pattern = True
		elif option in SEARCH_VALUES:
			if not equals:
				next(words, '')
		elif word == '--files':
			files = True
		elif word == '-' or not word.startswith('-'):
			paths.append(word)
	return paths if explicit_pattern or files else paths[1:]


def broad_target(arg: str, cwd: Path) -> bool:
	path = Path(arg).expanduser()
	if path.name == '*':
		path = path.parent
	if path.as_posix() in ('.', 'core', 'code'):
		return True
	path = (cwd / path).resolve()
	return path == WORKSPACE_ROOT or is_repo(path) or (path.name in ('core', 'code') and is_repo(path.parent))


def dumped_doc(name: str, args: list[str], cwd: Path) -> str:
	amount, unit, targets = '10', 'lines', []  # head/tail default to ten lines
	words = iter(args)
	for word in words:
		if word == '--':
			targets.extend(words)
			break
		if name != 'cat' and (match := DUMP_COUNT.fullmatch(word)):
			option, number = match.groups()
			amount = number or next(words, '')
			unit = 'bytes' if option.startswith(('-c', '--bytes')) else 'lines'
		elif not word.startswith('-'):
			targets.append(word)
	for target in targets:
		path = cwd / Path(target).expanduser()
		if '.wos' in path.parts or not planning_doc(path.name):
			continue
		if name == 'cat' or (name == 'tail' and amount in ('+0', '+1')) or (name == 'head' and amount == '-0'):
			return path.name
		if name == 'tail' and amount.startswith('+'):
			continue  # starts after the first line or byte
		count = int(amount.lstrip('-') if name == 'tail' else amount)
		for match_path in map(Path, iglob(str(path))):
			if match_path.is_file() and count >= 0 and (match_path.stat().st_size <= count if unit == 'bytes'
			                                          else not more_lines(match_path, count)):
				return match_path.name
	return ''


def shell_detail(command: str, cwd: Path) -> str:
	lexer = shlex.shlex(command_only(command), posix=True, punctuation_chars=';&|()<>\n')
	lexer.whitespace, lexer.whitespace_split = ' \t\r', True
	words, piped_input, redirected = [], False, False
	for word in chain(lexer, [';']):
		if not word or word.strip(';&|()<>\n'):
			if not redirected:
				words.append(word)
			continue
		if word.startswith(('>', '<')):
			redirected = True
			piped_input |= word.startswith('<')
			continue
		argv = list(dropwhile(lambda arg: Path(arg).name in ('rtk', 'proxy', 'env', 'command', 'sudo')
		                      or re.match(r'^[A-Za-z_]\w*=', arg), words))
		words, redirected = [], False
		if argv:
			name, *args = argv
			name = Path(name).name
			if name == 'cd' and len(args) == 1 and word in ('&&', ';', '\n'):
				cwd = (cwd / Path(args[0]).expanduser()).resolve()
			elif name in ('rg', 'grep', 'find'):
				if name == 'find':
					paths = list(takewhile(lambda arg: not arg.startswith(('-', '!')),
					                       dropwhile(lambda arg: arg in ('-H', '-L', '-P'), args)))
				else:
					paths = grep_paths(args)
					if not paths and (piped_input or (name == 'grep' and not any(
					        re.fullmatch(r'-\w*[rR]\w*|--(?:dereference-)?recursive', arg) for arg in args))):
						piped_input = word == '|'
						continue
				indexed = any('.wos' in Path(p).parts or Path(p).name == 'lut.py' or p.endswith('session/state')
				              for p in paths)
				if not indexed and any(broad_target(p, cwd) for p in paths or [str(cwd)]):
					return f'{name} broad search'
			elif name in ('cat', 'head', 'tail') and word != '|' and (doc := dumped_doc(name, args, cwd)):
				return f'{name} {doc}'
		piped_input = word == '|'
	return ''


def record_fire(session_id: str, kind: str, detail: str) -> None:
	try:
		path = Path(os.environ.get('WOS_FIRES_PATH') or session_state('fires.tsv'))
		with locked(path.with_suffix(path.suffix + '.lock')), path.open('a', encoding='utf-8', newline='\n') as handle:
			if not handle.tell():
				handle.write('ts\tfeature\tsession\tkind\tdetail\n')
			stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
			session, detail = ' '.join(session_id.split()), ' '.join(detail.split())
			handle.write(f'{stamp}\tlut-redirect\t{session}\t{kind}\t{detail}\n')
	except (OSError, ValueError):
		pass


def main() -> int:
	try:
		if not feature_law.is_enabled('lut-redirect'):
			return 0
		raw, tool, tool_input, session_id, cwd = parse_stdin()
		kind = capability(tool, tool_input)
		base = Path(os.path.abspath(cwd))
		limit = load_limits().get('LUT_READ_LINES', 0)
		if kind == 'shell':
			workdir = tool_input.get('cwd') or tool_input.get('workdir') or '.'
			detail = shell_detail(tool_input.get('command', ''), base / Path(workdir).expanduser())
			note = READ_NOTE if detail.startswith(('cat ', 'head ', 'tail ')) else SEARCH_NOTE
		elif kind == 'read' and limit > 0 and not is_subagent(raw):
			detail, note = read_detail(tool_input, base, limit), READ_NOTE
		else:
			return 0
		if detail:
			print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': note}}))
			record_fire(session_id, kind, detail)
	except (OSError, RuntimeError, TypeError, ValueError):
		pass  # an advisory gate fails open
	return 0


if __name__ == '__main__':
	sys.exit(main())

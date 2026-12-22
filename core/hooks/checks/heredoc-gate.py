#!/usr/bin/env python3
# PreToolUse: Bash — a shell heredoc that writes a workspace file meets none of the file gates.
#
# `size-gate.py`, `facade-gate.py`, `spec-read-gate.py` and `issues-gate.py` are all `PreToolUse:
# Edit|Write`, so `cat > file << 'EOF'` walks past every one: 128 such calls measured here
# (2026-08-15). See core/hooks/SPECS.md. Two arms, because a payload has two ways to write: the
# shell's redirects and `tee`, and a body fed to an interpreter's stdin, read only when it BOTH
# calls a write verb and names a git-tracked path (2026-09-04, two ISSUES.md sections deleted).
# Warns, never blocks: the hook fires AFTER the payload was emitted, so blocking only re-spends it.
import json
import re
import subprocess
import sys
from itertools import takewhile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feature_law  # noqa: E402
import scoreboard  # noqa: E402
from hook_input import capability, parse_stdin
from platform_law import rel  # noqa: E402

WORKSPACE_ROOT = Path(__file__).resolve().parents[3]

# `<<<` is not an opener; SEGMENT unquotes `"d"/f.txt`; QUOTES serves only unbalanced lines; PARENS finds what closes `((`.
OPENER = re.compile(r'<<(?!<)-?[ \t]*((?:\\.|\'[^\'\n]*\'|"[^"\n]*"|[^\s;|&<>()`\'"\\])+)')
REDIRECT = re.compile(r'(?<!>)>>?([|&]?)[ \t]*([^\s;|&<>()`]+)')
TEE = re.compile(r'(?<![\w-])tee(?=[ \t<>])')
ARG = re.compile(r'[ \t]*(?:(?:\d*(?:>>?[|&]?|<<?<?-?&?)|&>>?)[ \t]*[^\s;|&<>()`]*|([^\s;|&<>()`]+))')
SEGMENT = re.compile(r'\$\'((?:\\.|[^\'\\])*)\'|\'([^\']*)\'|"((?:\\.|[^"\\])*)"|\\(.)|(.)', re.S)
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', "'": "'", '"': '"', '\\': '\\'}
# `case`/`esac` count only as commands: their pattern `)` must not close the `$(` around them.
CASE = re.compile(r'(case|esac)(?![^\s;|&<>()`])')
COMMAND = re.compile(r'(?:^|[;|&()`\n{!]|\b(?:then|do|else|if|elif|while|until)[ \t])[ \t]*$')
# An interpreter reading its script from stdin: `python3 - <<'EOF'`, `"$(sh core/run --python)" -`.
STDIN_DASH = re.compile(r'(?:^|[\s"\')])-\s+<<')
# A write performed INSIDE that script. Python and node, the two interpreters reached this way here.
WRITE_VERB = re.compile(r'\b(?:write_text|write_bytes|writeFileSync|appendFileSync|os\.replace'
                        r'|os\.rename|shutil\.(?:copy|copy2|move))\s*\(|\bopen\s*\([^)]*[\'"][wax]')
# A quoted string shaped like a filename. The body is the model's text, so this only proposes.
QUOTED = re.compile(r'[\'"]([^\'"\n]{2,200}\.[A-Za-z0-9]{1,8})[\'"]')
SED_INPLACE = re.compile(r'\bsed\s+(?:-\S+\s+)*?-i\S*\s+(?:-e\s+)?(?:\'[^\']*\'|"[^"]*"|\S+)\s+([^\s;|&<>()]+)')
INLINE = re.compile(r'\b(?:python\d*(?:\.\d+)?|node)\s+-[ce]\s+(\'[^\']*\'|"[^"]*")')
QUOTES = re.compile(r'\'[^\']*\'|"[^"]*"')
PARENS = re.compile(r'\\.|\'[^\']*\'|"(?:\\.|[^"\\])*"|[()]', re.S)

def arithmetic(text: str, start: int) -> bool:
	"""Does the `((` before `start` close with `))`? If not, it is two nested subshells."""
	depth = 0
	for hit in PARENS.finditer(text, start):
		if hit[0] == ')' and not depth:
			return text.startswith('))', hit.start())
		depth += {'(': 1, ')': -1}.get(hit[0], 0)
	return False

def scan(text: str) -> tuple:
	"""One pass: (lines, bodies, pending heredocs, balanced). A line is (raw, mask, opens_heredoc), split
	at code newlines only; the mask is same-length, quoted text as `a`, comments as spaces."""
	mask, stack, pending, lines, bodies = list(text), [], [], [], []
	i, start, opened, size = 0, 0, False, len(text)

	def blank(begin: int, end: int, char: str = 'a'):
		mask[begin:end] = char * (end - begin)

	while i < size:
		char, top = text[i], stack[-1] if stack else ''
		quoted = top == '"' or (top == '{' and '"' in stack)
		step = 1
		if char == '\\':
			step = len(text[i:i + 2])
			if text[i + 1:i + 2] == '\n':   # inside a word or quotes it joins; elsewhere it separates
				joins = quoted or not {(mask[i - 1:i] or [' '])[0], text[i + 2:i + 3] or ' '} & set(' \t\n;|&()<>')
				blank(i, i + 2, 'a' if joins else ' ')
			elif quoted or not text[i + 1:i + 2].isalnum():
				blank(i + 1, i + step)   # `\tee` stays readable
		elif text.startswith(('$$', '<<<'), i):
			step = 2 if char == '$' else 3
		elif text.startswith('$((', i) and arithmetic(text, i + 3):
			stack, step = [*stack, '(('], 3
		elif text.startswith(('$(', '${'), i):
			stack, step = [*stack, '$(' if text[i + 1] == '(' else '{'], 2
		elif char in '`"':
			stack.pop() if top == char else stack.append(char)
		elif quoted and not (top == '{' and char == '}'):
			blank(i, i + 1)
		elif char == "'" or text.startswith("$'", i):
			ansi = char == '$'
			end = re.compile(r"(?:\\.|[^'\\])*'" if ansi else r"[^']*'", re.S).match(text, i + 1 + ansi)
			if not end:
				return lines, bodies, pending, False
			blank(i + 1 + ansi, end.end() - 1)
			step = end.end() - i
		elif (char == '}' and top == '{') or (char == ')' and top in ('(', '$(', '(((')):
			stack.pop()
		elif char == ')' and top == '((' and text.startswith('))', i):
			stack, step = stack[:-1], 2
		elif text.startswith('((', i) and top != '((' and arithmetic(text, i + 2):
			stack, step = [*stack, '(('], 2
		elif (char in 'ce' and '$(' in stack and (word := CASE.match(text, i))
		      and COMMAND.search(''.join(mask[max(0, i - 40):i]))
		      and not (word[1] == 'case' and re.match(r'\s*[)|]', text[i + 4:]))):
			stack, step = [*stack, 'case'] if word[1] == 'case' else stack[:-1] if top == 'case' else stack, 4
		elif char == '(':
			stack.append('(((' if top in ('((', '(((') else '(')   # a paren inside arithmetic stays masked
		elif top in ('{', '((', '((('):
			blank(i, i + 1, 'a' if char in '<>' else char)
		elif char == '#' and (not i or mask[i - 1] in ' \t\n;|&()`'):
			end = re.compile('[\n`]' if '`' in stack else '\n').search(text, i)
			step = (end.start() if end else size) - i
			blank(i, i + step, ' ')
		elif char == '<' and (hit := OPENER.match(text, i)):
			if re.match(r'[A-Za-z_]', word := unquote(hit[1])):
				pending, opened = [*pending, word], True
			step = hit.end() - i
		elif char == '\n':
			lines.append((text[start:i], ''.join(mask[start:i]), opened))
			interpreted = bool(STDIN_DASH.search(lines[-1][0]))
			while pending:   # consume each queued body, in order
				delimiter, body = pending.pop(0), []
				while i < size:
					end = size if (end := text.find('\n', i + 1)) < 0 else end
					line = text[i + 1:end]
					closes = '$(' in stack and line.strip().startswith(delimiter + ')')   # `EOF)`
					if closes or line.strip() == delimiter:
						bodies.append(('\n'.join(body), interpreted))
						i = i + line.index(delimiter) + len(delimiter) if closes else end
						break
					body.append(line)
					i = end
			start, opened = i + 1, False
		i += step
	lines.append((text[start:], ''.join(mask[start:]), opened))
	return lines, bodies, pending, not stack

def by_line(command: str) -> tuple:
	"""Fail closed: an unbalanced payload is read line by line, and no line is skipped as a body."""
	source, lines, bodies = command.split('\n'), [], []
	for index, line in enumerate(source):
		found, _, _, balanced = scan(line)
		hit = OPENER.search(line)
		blank = QUOTES.sub(lambda m: m[0][0] + 'a' * (len(m[0]) - 2) + m[0][0], line)
		lines += found if balanced else [(line, blank, bool(hit))]
		if hit and STDIN_DASH.search(line):   # an interpreted body is also read whole
			body = takewhile(lambda row: row.strip() != unquote(hit[1]), source[index + 1:])
			bodies.append(('\n'.join(body), True))
	return lines, bodies

def ansi(found: re.Match) -> str:
	return chr(int(found[1][1:], 16)) if found[1][:1] == 'x' and found[1][1:] else ESCAPES.get(found[1], found[0])

def unquote(word: str) -> str:
	return ''.join(
		re.sub(r'\\(x[0-9A-Fa-f]{1,2}|.)', ansi, hit[1], flags=re.S) if hit[1] is not None
		else re.sub(r'\\(["\\$`])|\\\n', lambda m: m[1] or '', hit[3]) if hit[3] is not None
		else hit[2] or (hit[4] or '').strip('\n') or hit[5] or ''
		for hit in SEGMENT.finditer(word))

def tee_operands(raw: str, mask: str, at: int) -> list:
	"""Spans of the files one `tee` names, redirects stepped over; after `--` a dash starts a name."""
	spans, literal = [], False
	while token := ARG.match(mask, at):
		at, word = token.end(), unquote(raw[slice(*token.span(1))]) if token[1] else ''
		if word and (literal or not word.startswith('-')):
			spans.append(token.span(1))
		literal = literal or word == '--'
	return spans

def targets(raw: str, mask: str) -> list:
	"""Paths one line writes by redirect or `tee`, matched on the mask, read from raw."""
	spans = [hit.span(2) for hit in REDIRECT.finditer(mask)   # `>&"1"` is still a descriptor
	         if not (hit[1] == '&' and re.fullmatch(r'\d+-?|-', unquote(raw[slice(*hit.span(2))])))]
	spans += [span for hit in TEE.finditer(mask) for span in tee_operands(raw, mask, hit.end())]
	# `> "$OUT"` names a variable, not a file: an unexpanded name is no target to resolve.
	names = [unquote(raw[begin:end]) for begin, end in sorted(set(spans))]
	return [name for name in names if name and not name.startswith(('$', '/dev/'))]

def body_writes(body: str, cwd: str) -> list:
	"""Tracked paths an interpreted body writes: a write verb AND a tracked name, never one alone."""
	names = sorted({match.group(1) for match in QUOTED.finditer(body)})
	if not names or not WRITE_VERB.search(body):
		return []
	done = subprocess.run(['git', '-C', cwd or str(WORKSPACE_ROOT), 'ls-files', '--', *names],
	                      capture_output=True, text=True, encoding='utf-8', errors='replace')
	return [line for line in done.stdout.splitlines() if line.strip()]

def in_workspace(target: str, cwd: str) -> Path | None:
	"""The path, if it lands inside the workspace. A write to /tmp is not this gate's business."""
	try:
		path = Path(target).expanduser()
		resolved = (path if path.is_absolute() else Path(cwd or '.') / path).resolve()
		resolved.relative_to(WORKSPACE_ROOT)
	except (ValueError, OSError, RuntimeError):
		return None
	return resolved

def candidates(command: str, cwd: str, every_line: bool = False) -> list:
	"""Unresolved names written: opener lines and interpreted bodies; `every_line` is the branch lock's."""
	lines, bodies, _, balanced = scan(command)
	if not balanced:
		lines, bodies = by_line(command)
	found: list = []
	for raw, mask, opened in lines:
		if opened or every_line:
			found += targets(raw, mask)
		if every_line:
			found += [unquote(name) for name in SED_INPLACE.findall(raw) if not name.startswith('-')]
			for code in INLINE.findall(raw):
				found += body_writes(code[1:-1], cwd)
	for body, interpreted in bodies:
		found += body_writes(body, cwd) if interpreted else []
	return list(dict.fromkeys(found))

def written_paths(command: str, cwd: str) -> list:
	"""The workspace files a payload's heredocs write — what this gate warns about."""
	paths = (in_workspace(name, cwd) for name in candidates(command, cwd))
	return list(dict.fromkeys(path for path in paths if path))

def main() -> int:
	if not feature_law.is_enabled('heredoc-gate'):
		return 0  # switched off: a disabled gate does not block, and does not pretend it ran
	_raw, tool, tool_input, _session, cwd = parse_stdin()
	if capability(tool, tool_input) != 'shell':
		return 0  # by capability, never by name — a harness may expose a second shell
	if not (paths := written_paths(str(tool_input.get('command', '')), cwd)):
		return 0
	# Never exits 2, so `blocked` is always zero; `found` is what it caught (core/hooks/scoreboard.py).
	scoreboard.record('heredoc-gate', 'found')
	names = ', '.join(rel(p, WORKSPACE_ROOT) for p in paths[:3])
	print(json.dumps({'hookSpecificOutput': {
		'hookEventName': 'PreToolUse',
		'additionalContext': f'⚠ UNGATED WRITE — {names}: heredoc skips file gates. Use the Write tool.'}}))
	return 0


if __name__ == '__main__':
	sys.exit(main())

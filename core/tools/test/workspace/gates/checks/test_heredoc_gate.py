# T0 the heredoc gate: a shell write to a workspace file must not walk past the file gates.
#
# The write gates and the other file checks are `PreToolUse: Edit|Write`, so `cat > f << 'EOF'` met
# none of them — 128 such calls in this workspace's transcripts, among them brain/INBOX.md and
# HISTORY.md, both written past the size gate and the first-line-comment check.
#
# The silence cases matter more than the firing ones. Stdin-to-an-interpreter is 44% of heredoc
# volume here and is throwaway analysis; a gate that fires on all of those is a gate that gets
# switched off, and it would fire on every cost-measurement script in core/tools/wos/session/.
# Such a body CAN write — that half is b20260904, and its spec sits beside this file.
import importlib.util
import json
import subprocess

import pytest

from conftest import WORKSPACE_ROOT
from platform_law import interpreter, posix

GATE = WORKSPACE_ROOT / 'core/hooks/checks/heredoc-gate.py'
# The cases below need this clone's root spelled INSIDE a shell command, which is the boundary's
# `posix` case exactly. They were an absolute path on one machine, so on any other clone the gate
# correctly found no workspace file and the test read as a gate that had stopped firing.
WS = posix(WORKSPACE_ROOT)


def run(command: str, tool: str = 'Bash', tool_input: dict | None = None) -> str:
	"""The context the gate would inject, or '' when it stays silent."""
	payload = json.dumps({'tool_name': tool, 'cwd': str(WORKSPACE_ROOT),
	                      'tool_input': {'command': command} if tool_input is None else tool_input})
	done = subprocess.run([interpreter(), str(GATE)], input=payload,
	                      capture_output=True, text=True, encoding='utf-8')
	assert done.returncode == 0, f'the gate must never block: {done.stderr}'
	if not done.stdout.strip():
		return ''
	return json.loads(done.stdout)['hookSpecificOutput']['additionalContext']


@pytest.mark.parametrize('command', [
	f"cat > {WS}/brain/INBOX.md << 'EOF'\nx\nEOF",
	f"cat >> {WS}/HISTORY.md <<'EOF'\nx\nEOF",
	f"tee {WS}/notes.md <<'EOF'\nx\nEOF",
	f"tee -a {WS}/notes.md <<'EOF'\nx\nEOF",
	"cat > notes.md <<'EOF'\nx\nEOF",
])
def test_a_heredoc_that_writes_a_workspace_file_is_named(command):
	"""Both spellings and both append forms, absolute and relative to cwd."""
	assert 'UNGATED WRITE' in run(command)


@pytest.mark.parametrize('command', [
	"python3 - <<'EOF'\nprint(1)\nEOF",
	"python3 - 2>/dev/null <<'EOF'\nprint(1)\nEOF",
	"bash <<'EOF'\nls\nEOF",
	"cat <<'EOF'\njust printing\nEOF",
	f"grep x <<< '{WS}/a.md'",
	'echo hi',
	f'cat {WS}/README.md',
])
def test_analysis_and_ordinary_shell_stay_silent(command):
	"""Nothing here writes a workspace file, and a false fire is what kills a warn-only gate."""
	assert run(command) == ''


def test_a_write_outside_the_workspace_is_not_this_gate_s_business():
	"""Scratch files are the reason /tmp exists; gating them would be noise with no rule behind it."""
	assert run("cat > /tmp/scratch.md <<'EOF'\nx\nEOF") == ''


def test_a_redirect_inside_the_heredoc_body_is_text_not_shell():
	"""The body is data. Parsing it would fire on any script that merely mentions a path."""
	assert run(f"python3 - <<'EOF'\nopen('> {WS}/z.md', 'w')\nEOF") == ''


def test_the_message_names_one_action():
	"""AGENTS.md: agent-facing text names one flow. Two suggestions is a decision to improvise on."""
	message = run(f"cat > {WS}/x.md <<'EOF'\nx\nEOF")
	assert 'Write tool' in message
	assert message.count('Use ') == 1


def test_a_call_that_runs_no_command_is_not_touched():
	"""Registered on every tool since 2026-09-04, so what it declines is a payload shape rather
	than a name: a write carries a path and content, and Edit and Write have their own gates.

	The name is deliberately not the filter. `Write` carrying a `command` used to be the case
	here, and it is a payload no harness sends — while `PowerShell` carrying one is exactly what
	the old name matcher let through (b20260901-a-second-shell-tool-walks-past-every-read-gate)."""
	assert run('', tool='Write', tool_input={'file_path': f'{WS}/x.md', 'content': 'x'}) == ''


_SPEC = importlib.util.spec_from_file_location('heredoc_gate', GATE)
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)


def seen(command: str) -> list:
	"""What the branch lock reads: every line, not only heredoc openers."""
	return gate.candidates(command, str(WORKSPACE_ROOT), every_line=True)


@pytest.mark.parametrize('command', [
	'node -e "\nif (a >=0) x = () => p->q;\ny = i > b\n"',
	"awk '\n$1 > max { max = $1 }\n' in.txt",
	'python3 -c "\nprint(1 << n)\nprint(2 > 1)\n"',
	'echo ${x#y}',
	'if (( x > 3 )); then echo; fi',
	'ls 2>&1',
	'ls >&2',
	'ls >/dev/null',
	'ls 2>/dev/null',
	'x=$(cat <<EOF)\necho > ghost.txt\nEOF',
	'x=$(cat <<EOF\necho > ghost.txt\nEOF)',
	"cat <<'EOF'\necho > ignored.txt\nEOF",
	'cat <<"EOF"\necho > ignored.txt\nEOF',
])
def test_text_that_only_looks_like_a_redirect_is_silent(command):
	assert seen(command) == []


def test_an_escaped_delimiter_skips_its_body_only():
	assert seen('cat <<\\EOF\n> ignored.txt\nEOF\necho y > real.txt') == ['real.txt']


@pytest.mark.parametrize('command, name', [
	('echo > "ISSUES.md"', 'ISSUES.md'),
	('tee "ISSUES.md"', 'ISSUES.md'),
	('echo > "d"/f.txt', 'd/f.txt'),
	('tee /dev/null f.txt', 'f.txt'),
	('echo x | /usr/bin/tee f.txt', 'f.txt'),
	('echo x | \\tee f.txt', 'f.txt'),
	('echo 1>f', 'f'),
	('echo 2>f', 'f'),
	('echo &>f', 'f'),
	('echo >|f', 'f'),
	('echo >&f', 'f'),
	('echo "$(cmd > f)"', 'f'),
	('echo "`cmd > f`"', 'f'),
	("python3 -c \"\nfrom pathlib import Path\nPath('ISSUES.md').write_text('x')\n\"", 'ISSUES.md'),
	("# don't\necho > f.txt", 'f.txt'),
	("echo $'it\\'s'; echo > f.txt", 'f.txt'),
	('echo $((1<<n))\necho > f.txt', 'f.txt'),
	("echo don't\necho x > ISSUES.md", 'ISSUES.md'),
	('x=`date # now`; echo hi > f.txt', 'f.txt'),
	("echo ${x:-'}'} > f.txt", 'f.txt'),
	('echo ${x:-"}"}; echo hi > f.txt; echo "z"', 'f.txt'),
	("echo $$'x\\' > f.txt; echo 'y'", 'f.txt'),
	('((echo a; echo b) > f.txt)', 'f.txt'),
	('echo "$((echo hi > f.txt) )"', 'f.txt'),
])
def test_a_real_write_does_not_escape(command, name):
	assert seen(command) == [name]


@pytest.mark.parametrize('command, names', [
	('echo "$(case a in a) echo hi > result.txt;; esac)"', ['result.txt']),
	('echo "$(case a in (a) echo hi > result.txt;; b) :;; esac)"', ['result.txt']),
	('x=$(case a in a) cat <<EOF\n> ghost.txt\nEOF\n;; esac); echo > f.txt', ['f.txt']),
	('echo "$(echo case)" > f.txt', ['f.txt']),
	('ls 2>&"1"', []),
	('ls >&\'-\'', []),
	('echo x > "a\\"b.txt"', ['a"b.txt']),
	("echo x > $'a\\x20b.txt'", ['a b.txt']),
	('echo x > "a\\\nb.txt"', ['ab.txt']),
	('echo x > a\\\nb.txt', ['ab.txt']),
	('echo x | tee -- -first.txt', ['-first.txt']),
	('echo x | tee "--" -first.txt', ['-first.txt']),
	('echo x | tee first.txt 2>/dev/null second.txt', ['first.txt', 'second.txt']),
	('echo "$(case a in\ncase) cat <<EOF\n> ghost.txt\nEOF\n;; esac)"', []),
	('echo "$((1 + (3 > 2)))"', []),
	('echo "<<EOF\necho x > real.txt', ['real.txt']),
])
def test_quoting_case_and_tee_spellings_resolve(command, names):
	assert seen(command) == names


def test_a_heredoc_inside_a_substituted_case_is_an_opener():
	command = 'echo "$(case a in a) cat > result.txt <<EOF\nx\nEOF\n;; esac)"'
	assert gate.candidates(command, str(WORKSPACE_ROOT)) == ['result.txt']

# delegation.py — delegation contract text: parse, validate, build prompts, and read/flag/cut replies. Pure: no call, no disk write.

# YAML frontmatter avoids colon breakage; stable prefix (role, skills, format, task) aids caching; no self-rated confidence (lists trigger review).
from __future__ import annotations

import os, pathlib, re, yaml

CHARS_PER_TOKEN = 4
DEFAULT_BUDGET_TOKENS = 75_000
MAX_WRITE_PATHS = 5
CONTEXT_TOKENS = 3000   # inline up to here; larger goes by path, to a worker that reads files
RETURN_TOKENS = 1500    # what the orchestrator reads of an answer; the rest stays in the full file
STATUSES = ('ok', 'blocked', 'split', 'fail')
LISTS = ('Assumptions', 'Unverified', 'Left untouched')
RETURN_FORMAT = '''Reply in exactly this shape, the headings verbatim:
status: ok | blocked | split | fail
## Answer
<the answer>
## Assumptions
- <each assumption you made>, or: none
## Unverified
- <each claim you did not check yourself>, or: none
## Left untouched
- <each part of the task you did not cover>, or: none
## Questions
<only when blocked: what you searched, then at most 3 questions>
## Subtasks
<only when split: one subtask per line, no deeper>
Never rate your own confidence.'''
WRITE = '''## Write
Edit files in this directory, and only these (a path ending in / is a directory):
{paths}
The wrapper runs these checks after you exit, from this directory; make them pass, never edit what they run:
{checks}
Do NOT return status: blocked just because your sandbox lacks loopback, a browser, or external services — edit the files so the wrapper's checks pass, and list any checks you could not run locally under ## Unverified.
Your ## Answer says what you changed and why, in a few lines; never paste the files.'''
HEADINGS = ('Context', 'Last Failure', 'Answer', *LISTS, 'Questions', 'Subtasks')
_SECTION = re.compile(r'(?m)^## (' + '|'.join(HEADINGS) + r')[ \t]*\r?$')

def is_contract(text: str) -> bool:
    return text.startswith('---\n') and '\n---\n' in text[4:]

def load_roles(roles_dir: pathlib.Path) -> dict[str, str]:
    """Load {role_name: pre_prompt} from role markdown files, skipping _* and uppercase doc files."""
    roles = {}
    for path in sorted(roles_dir.glob('*.md')):
        if path.name.startswith('_') or path.stem.isupper():
            continue
        text = path.read_text(encoding='utf-8')
        head, body = text[4:].split('\n---\n', 1) if is_contract(text) else ('', text)
        meta = yaml.safe_load(head) or {} if head else {}
        roles[str(meta.get('name') or path.stem)] = body.strip()
    return roles

def resolve_skill(name: str, root: pathlib.Path) -> str:
    """Read a workspace skill's Markdown body, with the flat definition taking precedence."""
    if not isinstance(name, str) or not re.fullmatch(r'[\w-][\w.-]*', name):
        raise ValueError(f'contract: invalid skill name {name!r}')
    root = root.resolve()
    for path in (root / 'core/skills' / f'{name}.md', root / '.agents/skills' / name / 'SKILL.md', root / 'core/skills' / name / 'SKILL.md'):
        if path.is_file() and path.resolve().is_relative_to(root):
            text = require_file_path(path, local=False).read_text(encoding='utf-8')
            return (text[4:].split('\n---\n', 1)[1] if is_contract(text) else text).strip()
    raise ValueError(f'contract: skill {name!r} not found')

def render_contract(frontmatter: dict, body: str = '') -> str:
    """Serialize contract fields and Markdown for parse()."""
    head = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    return f'---\n{head}---\n{body}' + ('' if body.endswith('\n') else '\n')

def sections(body: str) -> dict:
    """{heading: text} for every `## heading` in the body, in order."""
    parts = _SECTION.split(body)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}

def parse(text: str) -> dict:
    """The frontmatter as a dict, `attempt` as (n, of), and the body's sections under 'sections'."""
    if not is_contract(text):
        raise ValueError('a contract starts with a --- YAML frontmatter --- block')
    head, body = text[4:].split('\n---\n', 1)
    c = yaml.safe_load(head) or {}
    n, _, of = str(c.get('attempt', '1/2')).partition('/')
    c['attempt'] = (int(n), int(of or 2))
    c.setdefault('budget_tokens', DEFAULT_BUDGET_TOKENS)
    c.setdefault('critic', 'auto')
    if isinstance(c['critic'], bool):
        c['critic'] = 'always' if c['critic'] else 'never'
    for key in ('read_paths', 'write_paths', 'checks', 'skills', 'criteria', 'examples'):
        c[key] = c.get(key) or []
    c['sections'] = sections(body)
    return c

def validate(c: dict, works: set, roles: set) -> None:
    """ValueError naming the first thing a run cannot keep: an answer reads, an artifact writes only write_paths and is held to checks; ≤2 tries."""
    missing = [k for k in ('goal', 'work', 'role', 'return') if not c.get(k)]
    n, of, art = *c['attempt'], c.get('return') == 'artifact'
    budget = c.get('budget_tokens', DEFAULT_BUDGET_TOKENS)
    problems = [f'missing {", ".join(missing)}' if missing else '',
                'return is answer or artifact (patch comes later)' if c.get('return') not in ('answer', 'artifact') else '',
                'an answer is read-only: write_paths and checks must be empty' if not art and (c['write_paths'] or c['checks']) else '',
                'an artifact needs write_paths and checks, written before delegating' if art and not (c['write_paths'] and c['checks']) else '',
                f'work {c.get("work")!r} is not in core/levels.txt (valid: {", ".join(sorted(works))})' if c.get('work') not in works else '',
                f'role {c.get("role")!r} is not in core/roles/ (valid: {", ".join(sorted(roles))})' if c.get('role') not in roles else '',
                'budget_tokens must be an integer >= 1000' if type(budget) is not int or budget < 1000 else '',
                'critic must be auto, always or never' if c.get('critic', 'auto') not in ('auto', 'always', 'never') else '',
                f'attempt {n}/{of}: at most 2 tries, and n ≤ of' if not 1 <= n <= of <= 2 else '',
                'attempt 2 needs a ## Last Failure section' if n > 1 and 'Last Failure' not in c['sections'] else '']
    if bad := next((p for p in problems if p), ''):
        raise ValueError(f'contract: {bad}')
    count = len(c['write_paths'])
    if count > MAX_WRITE_PATHS and c.get('allow_multi_write') is not True:
        raise ValueError(f'contract: single-responsibility limit: {count} write_paths (max {MAX_WRITE_PATHS}); split into smaller slices or set allow_multi_write: true')

def bundle(paths: list, root: pathlib.Path, budget: int = CONTEXT_TOKENS * CHARS_PER_TOKEN) -> tuple:
    """(inline text, paths left to read): each file inlined while the budget lasts, in order."""
    inline, by_path, used = [], [], 0
    for p in paths:
        f = root / p
        if not f.is_file():
            raise ValueError(f'contract: read_paths names {p}, which does not exist')
        text = f.read_text(encoding='utf-8', errors='replace')
        if used + len(text) <= budget:
            inline.append(f'### {p}\n{text}')
            used += len(text)
        else:
            by_path.append(p)
    return '\n\n'.join(inline), by_path

def prompt(c: dict, inline: str, by_path: list, timeout: int | None = None) -> str:
    """The return format and task, after the role and skill bodies supplied by ask."""
    s = c['sections']
    head = f'# Task\ngoal: {c["goal"]}\nwork: {c["work"]}  (attempt {c["attempt"][0]} of {c["attempt"][1]})'
    if timeout is not None:
        head += f'\ndeadline: {timeout}s'
    head += f'\nbudget: ~{c.get("budget_tokens", DEFAULT_BUDGET_TOKENS)} tokens\nReturn status: split early if finishing would require broad exploration exceeding this budget.'
    task = [head]
    task += [f'## {k}\n{s[k]}' for k in ('Context', 'Last Failure') if k in s]
    task += [f'## Files\n{inline}'] if inline else []
    task += [f'## Files to read yourself\n' + '\n'.join(by_path)] if by_path else []
    task += [WRITE.format(paths='\n'.join(c['write_paths']), checks='\n'.join(c['checks']))] if c.get('return') == 'artifact' else []
    if c['criteria']:
        task.append('## Criteria\n' + '\n'.join(f'- {criterion}' for criterion in c['criteria']))
    if c['examples']:
        task.append('## Examples\nMirror these workspace-relative references.\n' + '\n'.join(f'- {path}' for path in c['examples']))
    return f'{RETURN_FORMAT}\n\n' + '\n\n'.join(task) + '\n'

def list_items(text: str) -> list[str]:
    """The lines in a return list that contain evidence."""
    return [l for l in text.splitlines() if l.strip().lstrip('-* ').strip('.()').lower() not in ('', 'none', 'n/a')]

def read(text: str) -> dict:
    """status, the check (- or bad-format), and whether any of the three lists sends it to review."""
    head = [l for l in f'\n{text}'.partition('\n## ')[0].splitlines() if l.strip()][:6]
    head = [l.replace('*', '').replace('`', '').strip().lower() for l in head]
    statuses = {l.partition(':')[2].strip() for l in head if l.startswith('status:')}.intersection(STATUSES)
    status = statuses.pop() if len(statuses) == 1 else ''
    s = sections(text)
    items = lambda k: list_items(s.get(k, ''))  # noqa: E731
    asked = [l for l in items('Questions') if l.rstrip().endswith('?')]  # what it searched is prose, not a question
    bad = (not status or not s.get('Answer') or not all(k in s for k in LISTS)
           or (status == 'blocked' and not 1 <= len(asked) <= 3)
           or (status == 'split' and not items('Subtasks')))
    return {'status': status or '-', 'check': 'bad-format' if bad else '-',
            'review': any(items(k) for k in LISTS)}

def cut(text: str, limit: int = RETURN_TOKENS, full: str = '') -> str:
    """Cut the Answer first, then the whole reply if its other fields exceed the limit."""
    room = limit * CHARS_PER_TOKEN
    if len(text) <= room:
        return text
    heads = [h for h in _SECTION.finditer(text)]
    at = next((i for i, h in enumerate(heads) if h.group(1) == 'Answer'), None)
    start, end = (heads[at].end() + 1, heads[at + 1].start() if at + 1 < len(heads) else len(text)) if at is not None else (0, len(text))
    mark = f'\n[… cut — the full answer: {full}]\n'
    if room <= len(mark):
        return mark[:max(0, room)]
    keep = max(0, room - (len(text) - (end - start)) - len(mark))
    head, tail = keep // 2, keep - keep // 2
    out = text[:start + head] + mark + text[end - tail:]
    if len(out) <= room:
        return out
    head = (room - len(mark)) // 2
    tail = room - len(mark) - head
    return text[:head] + mark + text[len(text) - tail:]

def outside(changed: list, write_paths: list) -> list:
    """The changed paths no write_path covers: an exact path, or a directory prefix ending in /."""
    return [p for p in changed if not any(p == w or (w.endswith('/') and p.startswith(w)) for w in write_paths)]

def failure(out_of_scope: list, failed: list, changed: list, limit: int = 1200) -> str:
    """The ## Last Failure a retry gets: what broke, from the wrapper's own evidence, bounded."""
    lines = [] if changed else ['you changed no file']
    lines += [f'you changed {p}, outside write_paths: revert it' for p in out_of_scope]
    lines += [f'check failed (exit {code}): {cmd}\n{tail}' for cmd, code, tail in failed]
    return '\n'.join(lines)[-limit:]

LOOPBACK = re.compile(r'(?:https?://)?(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?/?', re.I)

class ConfidentialPayload(SystemExit): pass

def explicitly_local(rows) -> bool:
    return (isinstance(rows, (list, tuple)) and len(rows) == 1
            and rows[0]['worker'] == 'local' and rows[0].get('harness') == 'ollama'
            and bool(LOOPBACK.fullmatch(os.environ.get('OLLAMA_HOST', '').strip() or 'localhost')))

def require_payload(text: str, local: bool, path: str = '') -> None:
    import secret_law
    found = secret_law.scan_confidential(text, path)
    blocked = [kind for kind in found if not local or kind not in secret_law.OFFLINE_FINDINGS]
    if not blocked:
        return
    raise ConfidentialPayload(
        f'delegate: payload blocked under Portaria CNPq 3.004/2026 and LGPD ({", ".join(blocked)}). '
        'Remove credentials before delegating. Keep covered research material out of IAG, including Ollama. '
        'For other private material, use --only local (offline Ollama) where permitted, '
        'or send anonymized text cleared for external sharing.')

def require_file_path(file: pathlib.Path, local: bool) -> pathlib.Path:
    import secret_law
    path = file if file.name == secret_law.SECRET_FILE else file.resolve()
    require_payload('', local, str(path))
    return path

def require_read_paths(paths, root, local) -> None:
    for path in paths:
        file = require_file_path(root / path, local)
        if file.is_file():
            require_payload(file.read_text(encoding='utf-8', errors='replace'), local, path)

def check_step_payload(step, text, contract, source_file, row, root, sensitive, trusted_fn) -> None:
    local = explicitly_local([row])
    if source_file is not None:
        require_file_path(source_file, local)
    if not contract:
        require_read_paths(step['read_paths'], root, local)
    if sensitive and not trusted_fn(row):
        require_payload(text, local)
        if contract:
            require_read_paths(contract['read_paths'], root, local)
        raise ValueError(f'{step["id"]}: planned route is no longer eligible')

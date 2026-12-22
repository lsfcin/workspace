# Offline contract validation and headerless-contract guard for delegate/ask.
from __future__ import annotations

import re
from contextlib import suppress
from pathlib import Path

from yaml import YAMLError

import delegation
import pool
import workers
from delegation import ConfidentialPayload, require_payload, require_read_paths

_CONTRACT_CUE = re.compile(r'(?im)^(?:write_paths|read_paths|checks|budget_tokens|return)\s*:|^##\s+(?:Write|Last Failure)\b')


SENSITIVE = re.compile(r'(?i)(?:^|[\W_])(?:cnpq|lgpd|cpf|cnpj|pii|segredos?|\.env|confiden\w*|sens[ií]ve\w*|sensitive)(?:$|[\W_])')
EMIT_HELP = 'core/run tools/delegate/ask run --task "..." --write ... --check "..." --emit'


def workspace_path(root, name):
    if not name or Path(name).is_absolute() or not (path := (root / name).resolve()).is_relative_to(root.resolve()):
        raise ValueError(f'path must stay in the workspace: {name}')
    return path


def require_checks(checks, *, label='checks'):
    if not isinstance(checks, list) or not checks or any(not isinstance(cmd, str) or not cmd.strip() for cmd in checks):
        raise ValueError(f'{label}: provide at least one command and no blank entries')


def material(step, root, *, require_contracts=False, works=None):
    mandatory = step.get('kind', 'worker') == 'worker' and bool(step.get('write_paths'))
    validate = mandatory and require_contracts
    source = step.get('contract') or step.get('task', '')
    try:
        path = None
        if validate:
            source = step.get('contract')
            if not isinstance(source, str) or not source.strip():
                raise ValueError('write_paths require a contract')
            if '\n' not in source:
                path = workspace_path(root, source)
                if Path(source).suffix != '.md' or not path.is_file():
                    raise ValueError('contract must be an existing workspace .md file or inline YAML frontmatter')
        elif '\n' not in source and (len(source) < 256 or (mandatory and step.get('contract'))):
            with suppress(ValueError):
                path = workspace_path(root, source)
        is_file = path is not None and path.is_file()
        text = path.read_text(encoding='utf-8') if is_file else source
        try:
            c = delegation.parse(text) if delegation.is_contract(text) else {}
        except AttributeError as error:
            raise ValueError('YAML frontmatter must be a mapping') from error
        if c and (c.get('role') != step['role'] or delegation.outside(c['write_paths'], step['write_paths'])):
            raise ValueError('contract role and write_paths must agree with the plan')
        names = [p for data in (step, c) for key in ('read_paths', 'write_paths', 'examples') for p in data.get(key, ())]
        paths = [workspace_path(root, p) for p in names]
        if validate:
            if c:
                require_checks(c['checks'])
            if works is None:
                works = {r['work'] for r in pool.read_table(workers.ROOT / 'core/levels.txt', skip_comments=True)}
            roles = set(delegation.load_roles(workers.ROOT / 'core/roles'))
            # This is an offline check. The actual runner checks payload eligibility for its route.
            check_contract(text, works, roles, root, local=True)
    except (OSError, TypeError, ValueError, YAMLError, delegation.ConfidentialPayload) as error:
        if validate:
            detail = (error.problem or 'invalid YAML frontmatter') if isinstance(error, YAMLError) else str(error)
            raise ValueError(f'{step["id"]}: invalid write contract ({detail}). Generate one with {EMIT_HELP}') from error
        if isinstance(error, ValueError):
            raise ValueError(f'{step["id"]}: {error}') from error
        raise
    return text, c, bool(step.get('sensitive') or c.get('sensitive')
        or any(SENSITIVE.search(str(p)) for p in [*names, *paths, source if is_file else ''])
        or workers.secret_law.scan_text(text, Path('prompt')))


def looks_like_contract(text: str, role: str = '-') -> str | None:
    """Return a short reason if headerless text looks like a delegation contract."""
    if delegation.is_contract(text):
        return None
    if role == 'coder':
        return '--role coder requires a YAML frontmatter contract'
    if match := _CONTRACT_CUE.search(text):
        return f'contains contract cue {match.group(0).strip()!r} without YAML --- frontmatter'
    return None


def check_contract(text: str, works: set, roles: set, root: Path, *, local: bool = False) -> dict:
    """Full offline contract check (no model call); raises ValueError or ConfidentialPayload on failure."""
    require_payload(text, local)
    if not delegation.is_contract(text):
        raise ValueError('contract: missing YAML --- frontmatter --- (see core/tools/delegate/SPECS.md or ask run --task ... --emit)')
    c = delegation.parse(text)
    delegation.validate(c, works, roles)
    for path in c['examples']:
        workspace_path(root, path)
    paths = c['read_paths'] + (c['write_paths'] if c.get('return') == 'artifact' else []) + c['examples']
    require_read_paths(paths, root, local)
    for name in c['skills']:
        delegation.resolve_skill(name, root)
    delegation.bundle(c['read_paths'], root)
    return c


def validate_cli(prompt: str, works: set, roles: set, root: Path, *, local: bool = False) -> tuple[int, str]:
    """Run offline validation and return (exit_code, message)."""
    try:
        c = check_contract(prompt, works, roles, root, local=local)
    except (ValueError, ConfidentialPayload) as bad:
        return 1, str(bad)
    return 0, f'ok: {c["goal"]} ({c["work"]}/{c["role"]}, {c["return"]})'

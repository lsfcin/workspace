# Offline contract validation and headerless-contract guard for delegate/ask.
from __future__ import annotations

import pathlib
import re

import delegation
from delegation import ConfidentialPayload, require_payload, require_read_paths

_CONTRACT_CUE = re.compile(r'(?im)^(?:write_paths|read_paths|checks|budget_tokens|return)\s*:|^##\s+(?:Write|Last Failure)\b')


def looks_like_contract(text: str, role: str = '-') -> str | None:
    """Return a short reason if headerless text looks like a delegation contract."""
    if delegation.is_contract(text):
        return None
    if role == 'coder':
        return '--role coder requires a YAML frontmatter contract'
    if match := _CONTRACT_CUE.search(text):
        return f'contains contract cue {match.group(0).strip()!r} without YAML --- frontmatter'
    return None


def check_contract(text: str, works: set, roles: set, root: pathlib.Path, *, local: bool = False) -> dict:
    """Full offline contract check (no model call); raises ValueError or ConfidentialPayload on failure."""
    require_payload(text, local)
    if not delegation.is_contract(text):
        raise ValueError('contract: missing YAML --- frontmatter --- (see core/tools/delegate/SPECS.md or ask run --task ... --emit)')
    c = delegation.parse(text)
    delegation.validate(c, works, roles)
    for path in c['examples']:
        if not path or pathlib.Path(path).is_absolute() or not (root / path).resolve().is_relative_to(root.resolve()):
            raise ValueError(f'path must stay in the workspace: {path}')
    paths = c['read_paths'] + (c['write_paths'] if c.get('return') == 'artifact' else []) + c['examples']
    require_read_paths(paths, root, local)
    for name in c['skills']:
        delegation.resolve_skill(name, root)
    delegation.bundle(c['read_paths'], root)
    return c


def validate_cli(prompt: str, works: set, roles: set, root: pathlib.Path, *, local: bool = False) -> tuple[int, str]:
    """Run offline validation and return (exit_code, message)."""
    try:
        c = check_contract(prompt, works, roles, root, local=local)
    except (ValueError, ConfidentialPayload) as bad:
        return 1, str(bad)
    return 0, f'ok: {c["goal"]} ({c["work"]}/{c["role"]}, {c["return"]})'

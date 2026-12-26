# quota_http.py — shared stdlib HTTP JSON and auth_ref resolution helpers for quota adapters.
import json
import os
import urllib.request
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path

from quota_model import utc_stamp

DEFAULT_OPENCODE_AUTH = Path.home() / '.local/share/opencode/auth.json'


def resolve_runtime(env, opencode_auth_path, now) -> tuple[str, dict[str, str], Path]:
    stamp = utc_stamp(now or datetime.now(timezone.utc))
    env_map = dict(os.environ) if env is None else dict(env)
    auth_path = Path(opencode_auth_path) if opencode_auth_path is not None else DEFAULT_OPENCODE_AUTH
    return stamp, env_map, auth_path


def finite_float(val) -> float | None:
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and isfinite(val) else None


def http_get_json(url: str, headers: dict[str, str], timeout: float) -> dict:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def read_auth_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_opencode_key(path: Path, key_name: str) -> str | None:
    entry = read_auth_json(path).get(key_name)
    if isinstance(entry, dict) and isinstance(entry.get('key'), str) and entry['key'].strip():
        return entry['key'].strip()
    return None


def read_segredos(path: Path, var: str) -> str | None:
    try:
        lines = path.expanduser().read_text(encoding='utf-8').splitlines()
    except OSError:
        return None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, _, v = line.partition('=')
        if k.strip().removeprefix('export ').strip() == var:
            val = v.strip().strip('"').strip("'")
            return val or None
    return None


def resolve_single_ref(auth_ref: str, env: dict[str, str], auth_path: Path) -> tuple[str, str] | None:
    if auth_ref.startswith('env:'):
        var = auth_ref[4:]
        val = (env.get(var) or '').strip()
        return (var, val) if val else None
    if auth_ref.startswith('opencode:'):
        key_name = auth_ref[9:]
        val = read_opencode_key(auth_path, key_name)
        return (key_name, val) if val else None
    if auth_ref.startswith('segredos:'):
        path_part, _, var = auth_ref[9:].partition('#')
        val = read_segredos(Path(path_part), var)
        return (var, val) if val else None
    return None

# Session-close deterministic helpers: zero-token plan diff calibration and orphan/temp cleanup.
import importlib.machinery
import importlib.util
import pathlib
import re
import subprocess
import sys
import time


def plan_diff(root: pathlib.Path, session: str = '') -> None:
    """Run deterministic plan diff & calibration if ask supports it; never fail roundup."""
    ask_path = root / 'core/tools/delegate/ask'
    if not ask_path.is_file():
        return
    try:
        done = subprocess.run(
            [sys.executable, str(ask_path), 'plan', '--diff', '--apply-calibration'],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return
    if done.returncode != 0:
        return
    lines = [line for line in done.stdout.strip().splitlines() if line.strip()][:12]
    if not lines:
        return
    print('[Plan diff]')
    for line in lines:
        print(line)
    try:
        import soaking

        soaking.record_fire('plan-diff', session or '-', kind='fire', detail=f'{len(lines)}L', repo=root)
    except (ImportError, OSError, ValueError):
        pass


def _summarize_prune(result) -> str:
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, (tuple, list)) and result and any(bool(x) for x in result):
        count = result[0]
        extra = f' ({result[1]} B)' if len(result) > 1 and result[1] else ''
        return f'pruned {count} temp/agent files{extra}'
    if isinstance(result, dict) and any(result.values()):
        items = ', '.join(f'{k}={v}' for k, v in result.items() if v)
        return f'pruned {items}'
    if isinstance(result, int) and result > 0:
        return f'pruned {result} temp/agent files'
    return ''


def cleanup(root: pathlib.Path) -> None:
    """Reap orphaned worker PGIDs and sweep stale temp/agent files; never fail roundup."""
    parts = []
    reap_path = root / 'core/tools/wos/session/reap'
    if reap_path.is_file():
        try:
            done = subprocess.run(
                [sys.executable, str(reap_path), '--kill-orphans'],
                cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15,
            )
            out_text = done.stdout.strip()
            if done.returncode == 0 and out_text:
                m = re.search(r'freed (\d+) processes.*?removed (\d+) dead locks', out_text)
                if not m or int(m.group(1)) > 0 or int(m.group(2)) > 0:
                    parts.append(out_text)
        except (OSError, subprocess.SubprocessError):
            pass
    for prune_path in (root / 'core/hooks/session/session-prune.py',
                       root / 'core/tools/wos/session/session-prune',
                       root / 'core/tools/wos/session/session_prune.py'):
        if not prune_path.is_file():
            continue
        try:
            loader = importlib.machinery.SourceFileLoader('session_prune', str(prune_path))
            spec = importlib.util.spec_from_loader('session_prune', loader)
            if spec is not None:
                mod = importlib.util.module_from_spec(spec)
                loader.exec_module(mod)
                if hasattr(mod, 'sweep'):
                    try:
                        res = mod.sweep(time.time())
                    except TypeError:
                        res = mod.sweep()
                    if summary := _summarize_prune(res):
                        parts.append(summary)
        except Exception:
            pass
        break
    if parts:
        print(f'[Cleanup] {"; ".join(parts)}')

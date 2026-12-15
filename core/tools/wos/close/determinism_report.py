# Zero-token deterministic ROI, rework proxy, soaking, and 7d worker-mix report.
from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

CLOSE = Path(__file__).resolve().parent
ROOT = CLOSE.parents[3]
if str(CLOSE) not in sys.path:
    sys.path.insert(0, str(CLOSE))
import soaking  # noqa: E402

TOKEN_SAVED_PER_FIRE = {
    'lut-redirect': 800,
    'interface-first-reads': 1200,
    'md-surgical-reads': 1200,
    'rtk-compaction': 500,
    'wos-lut': 600,
    'wos-state': 400,
    'plan-diff': 300,
    'soaking-fires': 200,
}
DEFAULT_SAVED_PER_FIRE = 300
OK_VALUES = {'ok', 'pass', '+1', '1', 'success'}


def _parse_ts(raw: str) -> datetime | None:
    text = (raw or '').strip()
    if not text or text == '-':
        return None
    try:
        dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(timezone.utc)


def _read_tsv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    try:
        with path.open(encoding='utf-8', newline='\n') as stream:
            return list(csv.DictReader(stream, delimiter='\t'))
    except (OSError, UnicodeError):
        return []


def _int_or_zero(raw: str) -> int:
    try:
        return max(0, int((raw or '').strip()))
    except ValueError:
        return 0


def summarize_fires(fires_path: Path) -> dict:
    fires_by_feat: Counter[str] = Counter()
    sessions_by_feat: defaultdict[str, set[str]] = defaultdict(set)
    all_sessions: set[str] = set()
    by_kind: Counter[str] = Counter()
    for row in _read_tsv(fires_path):
        feature = (row.get('feature') or '').strip()
        session = (row.get('session') or '').strip().lower()
        kind = (row.get('kind') or '').strip().lower()
        if not feature or kind == 'register' or session in soaking.PLACEHOLDERS:
            continue
        fires_by_feat[feature] += 1
        sessions_by_feat[feature].add(session)
        all_sessions.add(session)
        if kind:
            by_kind[kind] += 1
    saved = sum(count * TOKEN_SAVED_PER_FIRE.get(feat, DEFAULT_SAVED_PER_FIRE)
                for feat, count in fires_by_feat.items())
    rates = {feat: TOKEN_SAVED_PER_FIRE.get(feat, DEFAULT_SAVED_PER_FIRE)
             for feat in sorted(fires_by_feat)}
    by_feature = {
        feat: {'fires': count, 'sessions': len(sessions_by_feat[feat])}
        for feat, count in fires_by_feat.most_common()
    }
    return {
        'total': sum(fires_by_feat.values()),
        'sessions': len(all_sessions),
        'by_feature': by_feature,
        'by_kind': dict(by_kind),
        'saved_tokens': saved,
        'rates': rates,
    }


def summarize_rework(runs_path: Path) -> dict:
    rows = _read_tsv(runs_path)
    ok = failures = retries = retried_runs = critic_fails = 0
    step_counts: Counter[tuple[str, str]] = Counter()
    for row in rows:
        status = (row.get('status') or '').strip().lower()
        if status == 'ok':
            ok += 1
        else:
            failures += 1
        run_retries = _int_or_zero(row.get('retries') or '0')
        retries += run_retries
        retried_runs += int(run_retries > 0)
        if (row.get('critic_verdict') or '').strip().lower() == 'fail':
            critic_fails += 1
        plan_id, step_id = (row.get('plan_id') or '').strip(), (row.get('step_id') or '').strip()
        if plan_id and step_id and plan_id != '-' and step_id != '-':
            step_counts[(plan_id, step_id)] += 1
    repeat_steps = sum(count - 1 for count in step_counts.values() if count > 1)
    return {
        'runs': len(rows),
        'ok': ok,
        'failures': failures,
        'retries': retries,
        'retried_runs': retried_runs,
        'critic_fails': critic_fails,
        'repeat_steps': repeat_steps,
    }


def summarize_worker_mix(runs_path: Path, workers_path: Path, days: int = 7,
                         now: datetime | None = None) -> dict:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    counts: defaultdict[str, dict[str, int]] = defaultdict(lambda: {'runs': 0, 'ok': 0})
    for row in [*_read_tsv(runs_path), *_read_tsv(workers_path)]:
        ts = _parse_ts(row.get('ts') or row.get('started_at') or row.get('date') or '')
        if ts is None or ts < cutoff:
            continue
        label = next((v.strip() for k in ('pool', 'route', 'worker', 'model')
                      if (v := row.get(k)) and v.strip() and v.strip() != '-'), 'unknown')
        status = (row.get('status') or row.get('verdict') or '').strip().lower()
        counts[label]['runs'] += 1
        if status in OK_VALUES:
            counts[label]['ok'] += 1
    ordered = dict(sorted(counts.items(), key=lambda item: (-item[1]['runs'], item[0])))
    return {'days': days, 'total': sum(v['runs'] for v in ordered.values()), 'by_worker': ordered}


def build_report(repo: Path, fires_path: Path | None = None, runs_path: Path | None = None,
                 workers_path: Path | None = None, days: int = 7,
                 now: datetime | None = None) -> dict:
    fires = fires_path if fires_path is not None else soaking.default_fires_path(repo)
    runs = runs_path if runs_path is not None else repo / 'core/state/plan_runs.tsv'
    workers = workers_path if workers_path is not None else repo / 'core/state/workers.tsv'
    return {
        'fires': summarize_fires(fires),
        'soaking': soaking.audit(repo, fires),
        'rework': summarize_rework(runs),
        'worker_mix': summarize_worker_mix(runs, workers, days=days, now=now),
    }


def format_report(report: dict) -> list[str]:
    f = report['fires']
    top = ', '.join(f"{k}={v['fires']}({v['sessions']}s)"
                    for k, v in list(f['by_feature'].items())[:5]) or 'none'
    rates = ', '.join(f'{k}={v}' for k, v in list(f['rates'].items())[:5])
    basis = f'{rates}, default={DEFAULT_SAVED_PER_FIRE}' if rates else f'default={DEFAULT_SAVED_PER_FIRE}'
    rw = report['rework']
    soak_counts = Counter(item['status'] for item in report['soaking'].values())
    soak_summary = ' '.join(f'{s}={soak_counts[s]}' for s in soaking.STATUSES) if soak_counts else 'none'
    mix = report['worker_mix']
    total_w = mix['total'] or 1
    mix_parts = ', '.join(
        f"{w}={d['runs']} ({round(100 * d['runs'] / total_w)}%, ok={d['ok']}/{d['runs']})"
        for w, d in mix['by_worker'].items()
    ) or 'none'
    return [
        '[Determinism ROI]',
        f"fires: {f['total']} across {f['sessions']} distinct session(s) | top: {top}",
        f"token-savings: ~{f['saved_tokens']} tok (transparent rates tok/fire: {basis})",
        (f"rework: runs={rw['runs']} ok={rw['ok']} fail={rw['failures']} "
         f"retries={rw['retries']} critic_fail={rw['critic_fails']} repeat_steps={rw['repeat_steps']}"),
        f'soaking: {soak_summary}',
        *soaking.format_report(report['soaking']),
        f"worker-mix ({mix['days']}d): total={mix['total']} | {mix_parts}",
    ]

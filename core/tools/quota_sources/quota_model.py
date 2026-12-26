# quota_model.py — core data model and sanitization helpers for universal quota snapshots.
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import isfinite
from typing import Any

VALID_KINDS = ('remaining_pct', 'balance_usd', 'remaining_requests', 'usage_only', 'unknown')
UTC_SECONDS = r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'
AUTH_REF = re.compile(r'native|env:[A-Z_a-z]\w*|opencode:[\w.-]+|segredos:[\w./-]+#[A-Z_a-z]\w*')
SECRET = re.compile(
    r'\b(?:Bearer\s+|sk-|AIza|ghp_)[\w./+=~-]+|[\w.+%-]+@[\w.-]+\.[a-z]{2,}'
    r'''|\b(?:api[ _-]?key|token|password|credential)["']?\s*[:=]\s*(?:"[^"]*"|'[^']*'|\S+)''', re.I)

parse_utc = datetime.fromisoformat


def as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def sanitize_detail(text: str) -> str:
    return SECRET.sub('[redigido]', text)


def utc_stamp(now: datetime) -> str:
    return as_utc(now).isoformat(timespec='seconds').replace('+00:00', 'Z')


@dataclass(frozen=True)
class Account:
    id: str
    provider: str
    auth_ref: str = 'native'
    label: str = ''
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not AUTH_REF.fullmatch(self.auth_ref) or SECRET.search(self.auth_ref):
            raise ValueError('auth_ref deve conter uma referência válida')
        if not self.id or '::' in self.id or not self.provider or any(SECRET.search(s) for s in (self.id, self.provider)):
            raise ValueError('ID de conta ou provedor inválido')
        object.__setattr__(self, 'label', sanitize_detail(self.label))


@dataclass(frozen=True)
class Bucket:
    account_id: str
    provider: str
    group: str
    metric: str
    kind: str
    value: float | int | None
    observed_at: str
    reset_at: str | None = None
    limit: float | int | None = None
    detail: str | None = None

    def __post_init__(self):
        if self.kind not in VALID_KINDS or not re.fullmatch(UTC_SECONDS, self.observed_at):
            raise ValueError('Tipo de quota ou timestamp de observação inválido')
        parse_utc(self.observed_at)
        if self.reset_at is not None and not parse_utc(self.reset_at).tzinfo:
            raise ValueError('Reset sem fuso horário')
        if any(type(v) not in (float, int) or not isfinite(v) for v in (self.value, self.limit) if v is not None):
            raise ValueError('Valor de quota inválido')
        for name in ('account_id', 'provider', 'group', 'metric', 'detail'):
            if name != 'detail' or self.detail is not None:
                object.__setattr__(self, name, sanitize_detail(getattr(self, name)))


def bucket_status(bucket: Bucket, now: datetime, stale_after_s: int = 900) -> str:
    now_utc = as_utc(now)
    if bucket.kind == 'unknown' or bucket.value is None:
        return 'unknown'
    if bucket.reset_at and parse_utc(bucket.reset_at) <= now_utc:
        return 'expired'
    return 'stale' if (now_utc - parse_utc(bucket.observed_at)).total_seconds() > stale_after_s else 'ok'

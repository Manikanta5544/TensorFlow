"""Database-backed fixed-window rate limiting.

Why the database: the API runs as serverless functions that share no memory, so
an in-process counter would be per instance and effectively useless. Postgres is
already on the request path, and a single atomic upsert (``INSERT .. ON CONFLICT
DO UPDATE .. RETURNING``) gives a correct shared counter with one round trip.

Fixed windows allow a burst of up to 2x the limit across a window boundary.
That is acceptable for abuse control; use a token bucket if exact smoothing matters.

Buckets are SHA-256 hashes, so the table never stores raw emails or IP addresses.
"""

import hashlib
import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from src.shared.config.settings import get_settings
from src.shared.exceptions.exceptions import RateLimitedError
from src.shared.ratelimit.models import RateLimitCounter

logger = logging.getLogger("tensorflow.ratelimit")

_CLEANUP_PROBABILITY = 0.01
_RETENTION = timedelta(days=2)


@dataclass(frozen=True)
class Rule:
    scope: str
    limit: int
    window_seconds: int

    @property
    def enabled(self) -> bool:
        return self.limit > 0


def client_ip(request: Request) -> str:
    if get_settings().TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def _bucket(scope: str, *identity: str) -> str:
    digest = hashlib.sha256("\x1f".join(identity).encode()).hexdigest()[:40]
    return f"{scope}:{digest}"


def _window_start(now: datetime, window_seconds: int) -> datetime:
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - epoch % window_seconds, tz=UTC)


def _upsert(db: Session, bucket: str, window_start: datetime) -> int:
    dialect = db.get_bind().dialect.name
    insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
    upsert = (
        insert(RateLimitCounter)
        .values(bucket=bucket, window_start=window_start, count=1)
        .on_conflict_do_update(
            index_elements=["bucket", "window_start"],
            set_={"count": RateLimitCounter.count + 1},
        )
        .returning(RateLimitCounter.count)
    )
    return int(db.execute(upsert).scalar_one())


def _read(db: Session, bucket: str, window_start: datetime) -> int:
    row = db.get(RateLimitCounter, (bucket, window_start))
    return row.count if row else 0


def _retry_after(now: datetime, window_start: datetime, window_seconds: int) -> int:
    return max(1, int((window_start + timedelta(seconds=window_seconds) - now).total_seconds()) + 1)


def _maybe_cleanup(db: Session, now: datetime) -> None:
    if random.random() < _CLEANUP_PROBABILITY:
        db.execute(delete(RateLimitCounter).where(RateLimitCounter.window_start < now - _RETENTION))


def hit(db: Session, rule: Rule, *identity: str, message: str | None = None) -> None:
    """Count one event; raise 429 once the limit for this window is exceeded."""
    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED or not rule.enabled:
        return
    now = datetime.now(UTC)
    window = _window_start(now, rule.window_seconds)
    bucket = _bucket(rule.scope, *identity)
    try:
        count = _upsert(db, bucket, window)
        _maybe_cleanup(db, now)
        db.commit()
    except Exception:
        # Availability over strictness: if the counter store fails, do not take
        # the endpoint down with it. The failure is logged and visible.
        db.rollback()
        logger.exception("rate_limit_store_failed", extra={"extra_fields": {"scope": rule.scope}})
        return
    if count > rule.limit:
        logger.warning("rate_limited", extra={"extra_fields": {"scope": rule.scope, "count": count}})
        raise RateLimitedError(
            message or "Too many requests. Please wait a moment and try again.",
            retry_after=_retry_after(now, window, rule.window_seconds),
        )


def check_blocked(db: Session, rule: Rule, *identity: str, message: str | None = None) -> None:
    """Raise 429 if the counter is already at the limit, without counting this call.
    Used for failure counters: check before the attempt, ``hit`` after a failure."""
    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED or not rule.enabled:
        return
    now = datetime.now(UTC)
    window = _window_start(now, rule.window_seconds)
    try:
        count = _read(db, _bucket(rule.scope, *identity), window)
    except Exception:
        db.rollback()
        logger.exception("rate_limit_store_failed", extra={"extra_fields": {"scope": rule.scope}})
        return
    if count >= rule.limit:
        raise RateLimitedError(
            message or "Too many failed attempts. Please wait and try again.",
            retry_after=_retry_after(now, window, rule.window_seconds),
        )

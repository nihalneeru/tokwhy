"""Explain which sessions used up a usage-limit window (Codex's 5-hour or weekly limit).

Codex logs the limit's ``used_percent`` after every request, so each rise in that
number can be pinned on the session that made the request. Claude Code logs no
limit readings, so for Claude the window is estimated from weighted tokens alone.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from tokwhy.models import WEIGHTS, RateLimitSample, Session

SHORT_WINDOW = timedelta(hours=5)
WEEK = timedelta(days=7)


class Window(str, Enum):
    SHORT = "5h"
    WEEKLY = "weekly"

    @property
    def length(self) -> timedelta:
        return SHORT_WINDOW if self is Window.SHORT else WEEK

    def matches(self, sample: RateLimitSample) -> bool:
        is_short = sample.window_minutes <= 24 * 60
        return is_short if self is Window.SHORT else not is_short


@dataclass(frozen=True, slots=True)
class LimitRow:
    session: Session
    percent: float | None
    """Points of the limit this session used, when the agent logged readings."""
    weighted: float
    requests: int


@dataclass(frozen=True, slots=True)
class LimitReport:
    window: Window
    start: datetime
    end: datetime
    used_percent: float | None
    rows: list[LimitRow]
    before_first: float = 0.0
    """Points already used when the first logged reading came in: other devices, the
    web app, or sessions whose logs are gone."""

    @property
    def measured(self) -> bool:
        return self.used_percent is not None


def _root(session: Session, by_id: dict[str, Session]) -> Session:
    seen: set[str] = set()
    while session.parent_id and session.parent_id in by_id and session.id not in seen:
        seen.add(session.id)
        session = by_id[session.parent_id]
    return session


def _all_samples(sessions: Iterable[Session], window: Window) -> list[RateLimitSample]:
    samples = [s for session in sessions for s in session.rate_limits if window.matches(s)]
    return sorted(samples, key=lambda s: s.timestamp)


def latest_activity(sessions: Iterable[Session]) -> datetime | None:
    stamps = [s.ended_at for s in sessions if s.ended_at]
    return max(stamps) if stamps else None


def _bounds(
    samples: list[RateLimitSample], window: Window, anchor: datetime
) -> tuple[datetime, datetime]:
    before = [s for s in samples if s.timestamp <= anchor] or samples
    reading = before[-1] if before else None
    if reading and reading.resets_at:
        length = timedelta(minutes=reading.window_minutes)
        return reading.resets_at - length, reading.resets_at
    return anchor - window.length, anchor


def explain_limit(
    sessions: list[Session], window: Window = Window.SHORT, at: datetime | None = None
) -> LimitReport | None:
    """Attribute the limit window that contains ``at`` (default: the latest activity)."""
    flat: list[Session] = []
    stack = list(sessions)
    while stack:
        current = stack.pop()
        flat.append(current)
        stack.extend(current.children)
    by_id = {s.id: s for s in flat}

    samples = _all_samples(flat, window)
    if samples:
        # Follow the limit the most recent request was metered against.
        limit_id = samples[-1].limit_id
        samples = [s for s in samples if s.limit_id == limit_id]
    anchor = at or (samples[-1].timestamp if samples else latest_activity(flat))
    if anchor is None:
        return None
    start, end = _bounds(samples, window, anchor)

    # Each new high-water mark is charged to the session whose request produced it.
    # Using the high-water mark (not the last reading) keeps out-of-order or rounded
    # readings from being counted twice, so the shares always sum to the final percent.
    percent: dict[str, float] = defaultdict(float)
    used: float | None = None
    before_first = 0.0
    for sample in samples:
        if not start <= sample.timestamp <= end:
            continue
        if used is None:
            # The first reading already includes whatever was used before it, and that
            # request's own share cannot be told apart from it.
            before_first = used = sample.used_percent
            continue
        rise = sample.used_percent - used
        if rise > 0:
            percent[_root(by_id.get(sample.session_id, flat[0]), by_id).id] += rise
        used = max(used, sample.used_percent)

    weighted: dict[str, float] = defaultdict(float)
    requests: dict[str, int] = defaultdict(int)
    for session in flat:
        root = _root(session, by_id)
        cost = WEIGHTS[session.agent]
        for call in session.calls:
            if call.timestamp and start <= call.timestamp <= end:
                weighted[root.id] += cost.cost(call.usage)
                requests[root.id] += 1

    roots = {*percent, *weighted}
    rows = [
        LimitRow(
            session=by_id[rid],
            percent=percent.get(rid) if used is not None else None,
            weighted=weighted.get(rid, 0.0),
            requests=requests.get(rid, 0),
        )
        for rid in roots
    ]
    rows.sort(key=lambda r: (r.percent or 0.0, r.weighted), reverse=True)
    return LimitReport(
        window=window,
        start=start,
        end=end,
        used_percent=used,
        rows=rows,
        before_first=before_first,
    )

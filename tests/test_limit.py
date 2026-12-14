from __future__ import annotations

from datetime import timedelta

import pytest

from tokwhy.analysis import explain_limit
from tokwhy.analysis.limit import Window
from tokwhy.loader import Roots
from tokwhy.sources import codex

from .builders import START, CodexLog


def test_limit_rises_are_attributed_to_the_session_that_caused_them(roots: Roots) -> None:
    a = (
        CodexLog("a")
        .request(1_000, 0, limit_percent=10)
        .wait(20)
        .request(1_000, 0, limit_percent=30)
    )
    b = (
        CodexLog("b", start=START + timedelta(minutes=10))
        .request(1_000, 0, limit_percent=15)
        .wait(30)
        .request(1_000, 0, limit_percent=40)
    )
    sessions = [codex.parse(a.write(roots.codex)), codex.parse(b.write(roots.codex))]

    report = explain_limit(sessions, Window.SHORT)
    assert report is not None
    assert report.used_percent == 40
    assert report.end - report.start == timedelta(hours=5)
    shares = {row.session.id: row.percent for row in report.rows}
    # 10 was used before the first reading; then a: 15→30, b: 10→15 and 30→40.
    assert report.before_first == 10
    assert shares == pytest.approx({"a": 15.0, "b": 15.0})
    assert report.before_first + sum(r.percent or 0 for r in report.rows) == pytest.approx(40)

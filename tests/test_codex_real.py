"""Rollouts written by the real Codex CLI 0.177.4, driven by tools/codex-sim.

The model was a scripted fake server, so token counts are synthetic, but every
line was written by Codex itself, which pins tokwhy to the real file format.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tokwhy import loader
from tokwhy.analysis import explain, explain_limit
from tokwhy.analysis.explain import Kind
from tokwhy.analysis.limit import Window
from tokwhy.loader import Roots
from tokwhy.models import Agent
from tokwhy.sources import codex

FIXTURES = Path(__file__).parent / "fixtures" / "codex-0.177"
FIX_TASK = next(FIXTURES.glob("*.jsonl.zst"))  # compressed, like Codex stores older rollouts


@pytest.fixture
def codex_roots(tmp_path: Path) -> Roots:
    day = tmp_path / "codex" / "sessions" / "2026" / "12" / "14"
    day.mkdir(parents=True)
    for path in FIXTURES.iterdir():
        shutil.copy(path, day / path.name)
    return Roots(codex=tmp_path / "codex", claude=tmp_path / "claude")


def test_parses_compressed_rollout() -> None:
    session = codex.parse(FIX_TASK)
    assert session.id == "01a272d9-a13e-7d60-9045-3ff518398d6d"
    assert session.title is not None and session.title.startswith("The invoice rounding tests")
    assert session.models == ["gpt-5.5-codex"]
    assert len(session.calls) == 13
    assert session.cwd == "/home/dev/invoicer"
    assert any("src/invoicer/totals.py" in t.read_paths for t in session.tools)
    assert any("src/invoicer/totals.py" in t.write_paths for t in session.tools)
    assert {s.limit_id for s in session.rate_limits} == {"codex"}
    assert {s.window_minutes for s in session.rate_limits} == {300, 10080}


def test_explain_finds_the_scripted_causes() -> None:
    kinds = {f.kind for f in explain(codex.parse(FIX_TASK)).findings}
    assert {Kind.CARRIED, Kind.REREADS, Kind.CACHE_MISSES, Kind.HISTORY} <= kinds


def test_listing_and_limit_attribution(codex_roots: Roots) -> None:
    listed = list(loader.iter_sessions(Agent.CODEX, codex_roots))
    assert len(listed) == 2

    sessions = loader.load_recent(Agent.CODEX, Window.SHORT.length, roots=codex_roots)
    report = explain_limit(sessions, Window.SHORT)
    assert report is not None and report.used_percent is not None
    attributed = report.before_first + sum(r.percent or 0 for r in report.rows)
    assert attributed == pytest.approx(report.used_percent)
    assert report.rows[0].session.id == "01a272d9-a13e-7d60-9045-3ff518398d6d"

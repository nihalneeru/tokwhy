from __future__ import annotations

from tokwhy import report
from tokwhy.analysis import Explanation, explain
from tokwhy.loader import Roots
from tokwhy.sources import codex
from tokwhy.style import Style

from .builders import CodexLog


def _explanation(roots: Roots) -> Explanation:
    log = (
        CodexLog("r1")
        .user("speed up the build")
        .request(20_000, 0)
        .shell("1", ["cat", "src/huge.py"], "x" * 80_000)
        .request(40_000, 20_000)
        .request(42_000, 40_000)
        .request(44_000, 42_000)
    )
    return explain(codex.parse(log.write(roots.codex)))


def test_summary_names_top_causes(roots: Roots) -> None:
    text = report.summary(_explanation(roots))
    assert text.startswith("most of the cost came from ")
    assert "%)" in text


def test_plain_text_has_no_escape_codes(roots: Roots) -> None:
    text = report.explanation_text(_explanation(roots))
    assert "\033[" not in text
    assert "In short:" in text
    assert "WHERE THE COST WENT" in text


def test_colour_is_applied_when_enabled(roots: Roots) -> None:
    text = report.explanation_text(_explanation(roots), Style(color=True))
    assert "\033[1m" in text


def test_markdown_report(roots: Roots) -> None:
    text = report.explanation_markdown(_explanation(roots))
    assert text.startswith("## Why Codex session `r1` used its tokens")
    assert "| Part | Share |" in text
    assert "**Big tool outputs kept in context**" in text

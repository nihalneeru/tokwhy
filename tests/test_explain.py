from __future__ import annotations

from tokwhy.analysis import explain
from tokwhy.analysis.explain import Kind
from tokwhy.loader import Roots
from tokwhy.sources import codex

from .builders import CodexLog


def _kinds(log: CodexLog, roots: Roots) -> dict[Kind, str]:
    result = explain(codex.parse(log.write(roots.codex)))
    return {f.kind: f.title for f in result.findings}


def test_unchanged_rereads_are_flagged(roots: Roots) -> None:
    log = (
        CodexLog("r")
        .shell("1", ["cat", "big.py"], "x" * 20_000)
        .request(8_000, 0)
        .shell("2", ["cat", "big.py"], "x" * 20_000)
        .request(14_000, 8_000)
        .request(15_000, 14_000)
    )
    kinds = _kinds(log, roots)
    assert kinds[Kind.REREADS].startswith("1 re-read of 1 file ")
    assert Kind.CARRIED in kinds


def test_reread_after_edit_is_not_flagged(roots: Roots) -> None:
    log = (
        CodexLog("e")
        .shell("1", ["cat", "big.py"], "x" * 20_000)
        .request(8_000, 0)
        .patch("p", "big.py")
        .shell("2", ["cat", "big.py"], "x" * 20_000)
        .request(14_000, 8_000)
    )
    assert Kind.REREADS not in _kinds(log, roots)


def test_idle_gap_cache_miss(roots: Roots) -> None:
    log = CodexLog("c").request(50_000, 0).request(52_000, 50_000).wait(30).request(53_000, 0)
    result = explain(codex.parse(log.write(roots.codex)))
    (miss,) = [f for f in result.findings if f.kind is Kind.CACHE_MISSES]
    assert miss.details == ("idle for over 10 min, cache expired: 1 request, ~52.0k tokens",)


def test_findings_are_ranked_and_shared(roots: Roots) -> None:
    log = CodexLog("x").request(90_000, 0, output=5_000).request(95_000, 90_000)
    result = explain(codex.parse(log.write(roots.codex)))
    assert result.findings == sorted(result.findings, key=lambda f: f.weighted, reverse=True)
    assert all(0 < f.share <= 1 for f in result.findings)
    assert result.peak_context == 95_000

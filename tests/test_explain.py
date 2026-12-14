from __future__ import annotations

from tokwhy.analysis import explain
from tokwhy.analysis.explain import Kind
from tokwhy.loader import Roots
from tokwhy.sources import claude, codex

from .builders import ClaudeLog, CodexLog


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
    assert miss.details == ("idle longer than the 10 min cache lifetime: 1 request, ~52.0k tokens",)


def test_findings_are_ranked_and_shared(roots: Roots) -> None:
    log = CodexLog("x").request(90_000, 0, output=5_000).request(95_000, 90_000)
    result = explain(codex.parse(log.write(roots.codex)))
    assert result.findings == sorted(result.findings, key=lambda f: f.weighted, reverse=True)
    assert all(0 < f.share <= 1 for f in result.findings)
    assert result.peak_context == 95_000


def test_fixed_prompt_and_history_split_the_input(roots: Roots) -> None:
    log = CodexLog("h").request(20_000, 0).request(30_000, 20_000).request(50_000, 30_000)
    result = explain(codex.parse(log.write(roots.codex)))
    found = {f.kind: f for f in result.findings}
    assert found[Kind.BASE_PROMPT].title.startswith("A ~20.0k-token fixed prompt")
    assert found[Kind.HISTORY].title.startswith("Conversation history grew to ~30.0k")


def test_claude_hour_cache_and_resumed_session(roots: Roots) -> None:
    log = (
        ClaudeLog("k")
        .assistant("m1", fresh=5, read=0, write=40_000, hour_cache=True)
        .wait(20)
        .assistant("m2", fresh=5, read=40_000, write=1_000, hour_cache=True)
        .wait(60 * 24 * 2)
        .assistant("m3", fresh=5, read=0, write=42_000, hour_cache=True)
    )
    session = claude.parse(log.write(roots.claude))
    assert session.cache_ttl.total_seconds() == 3600
    result = explain(session)
    (miss,) = [f for f in result.findings if f.kind is Kind.CACHE_MISSES]
    assert miss.details[0].startswith("session resumed after a break of over 1 h: 1 request")

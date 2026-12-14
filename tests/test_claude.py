from __future__ import annotations

from tokwhy.loader import Roots
from tokwhy.sources import claude

from .builders import ClaudeLog


def test_parse_dedupes_content_blocks_and_reads_cache_fields(roots: Roots) -> None:
    log = (
        ClaudeLog("abc")
        .user("add a dark mode toggle")
        .assistant(
            "m1", fresh=10, read=0, write=20_000, tool=("t1", "Read", {"file_path": "/w/a.tsx"})
        )
        .result("t1", "y" * 4_000)
        .assistant("m2", fresh=5, read=20_000, write=1_500)
    )
    session = claude.parse(log.write(roots.claude))

    assert session.title == "add a dark mode toggle"
    assert len(session.calls) == 2
    first, second = session.calls
    assert first.usage.input == 20_010
    assert first.usage.cache_write == 20_000
    assert second.usage.cached == 20_000
    (tool,) = session.tools
    assert tool.read_paths == ("/w/a.tsx",)
    assert tool.next_call_index == 1


def test_inline_sidechain_and_subagent_files_become_children(roots: Roots) -> None:
    path = (
        ClaudeLog("main")
        .user("research this")
        .assistant("m1", fresh=10, read=0, write=5_000)
        .assistant("s1", fresh=10, read=0, write=3_000, sidechain=True)
        .write(roots.claude)
    )
    sub = path.with_suffix("") / "subagents"
    sub.mkdir(parents=True)
    child = ClaudeLog("main").user("find usages").assistant("a1", fresh=1, read=0, write=2_000)
    (sub / "agent-x1.jsonl").write_text((child.write(roots.claude, "tmp")).read_text())

    session = claude.parse(path)
    assert len(session.calls) == 1
    assert sorted(len(c.calls) for c in session.children) == [1, 1]
    assert session.total_usage.input == 5_010 + 3_010 + 2_001

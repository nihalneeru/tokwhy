from __future__ import annotations

from tokwhy import loader
from tokwhy.loader import Roots
from tokwhy.models import Agent
from tokwhy.sources import codex

from .builders import CodexLog


def test_parse_requests_tools_and_limits(roots: Roots) -> None:
    log = (
        CodexLog("s1")
        .user("<environment_context>cwd</environment_context>")
        .user("fix the login bug")
        .request(10_000, 0, limit_percent=2.0)
        .shell("c1", ["bash", "-lc", "cat src/login.py"], "x" * 8_000)
        .request(12_000, 9_000, reasoning=50, limit_percent=3.0, repeat=True)
        .compact()
        .request(4_000, 0)
    )
    session = codex.parse(log.write(roots.codex))

    assert session.agent is Agent.CODEX
    assert session.id == "s1"
    assert session.title == "fix the login bug"
    assert [c.usage.input for c in session.calls] == [10_000, 12_000, 4_000]
    assert session.calls[1].usage.cached == 9_000
    assert session.usage.reasoning == 50
    assert session.models == ["gpt-5-codex"]
    assert session.compactions == [2]

    (tool,) = session.tools
    assert tool.name == "exec_command"
    assert tool.read_paths == ("src/login.py",)
    assert tool.output_chars == 8_000
    assert tool.next_call_index == 1

    primary = [s for s in session.rate_limits if s.window_minutes == 300]
    assert [s.used_percent for s in primary] == [2.0, 3.0, 3.0]


def test_subagents_are_linked_and_hidden_from_listing(roots: Roots) -> None:
    CodexLog("parent").user("plan it").request(5_000, 0).write(roots.codex)
    source = {
        "subagent": {"thread_spawn": {"parent_thread_id": "parent", "agent_role": "explorer"}}
    }
    CodexLog("child", source=source).user("look around").request(3_000, 0).write(roots.codex)

    listed = [codex.read_header(p).get("id") for p in loader.iter_sessions(Agent.CODEX, roots)]
    assert listed == ["parent"]

    session = loader.find("parent", roots=roots)
    (child,) = session.children
    assert child.label == "explorer"
    assert session.total_usage.input == 8_000


def test_patch_marks_written_paths(roots: Roots) -> None:
    log = CodexLog("s2").patch("p1", "src/a.py").request(1_000, 0)
    (tool,) = codex.parse(log.write(roots.codex)).tools
    assert tool.write_paths == ("src/a.py",)

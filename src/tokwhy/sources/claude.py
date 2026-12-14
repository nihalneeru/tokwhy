"""Parser for Claude Code transcripts (``~/.claude/projects/<project>/<session>.jsonl``)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from tokwhy.models import Agent, ModelCall, Session, ToolCall, Usage
from tokwhy.sources._json import (
    JSONObject,
    first_text,
    integer,
    items,
    iter_jsonl,
    obj,
    parse_time,
    string,
    text_length,
)
from tokwhy.sources._shell import read_paths

_PATH_TOOLS = {
    "Read": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "Write": "file_path",
    "NotebookRead": "notebook_path",
    "NotebookEdit": "notebook_path",
}


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))


def session_files(home: Path | None = None) -> Iterator[Path]:
    """Yield top-level session transcripts, newest first. Subagent files are skipped."""
    root = (home or claude_home()) / "projects"
    if not root.is_dir():
        return
    files = list(root.glob("*/*.jsonl"))
    yield from sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def subagent_files(session_path: Path) -> list[Path]:
    """Subagent transcripts, stored as ``<session>/subagents/agent-*.jsonl``."""
    folder = session_path.with_suffix("") / "subagents"
    return sorted(folder.glob("*.jsonl")) if folder.is_dir() else []


def _usage(raw: JSONObject) -> Usage:
    fresh = integer(raw, "input_tokens")
    cache_read = integer(raw, "cache_read_input_tokens")
    cache_write = integer(raw, "cache_creation_input_tokens")
    long_write = integer(obj(raw, "cache_creation"), "ephemeral_1h_input_tokens")
    return Usage(
        input=fresh + cache_read + cache_write,
        cached=cache_read,
        cache_write=cache_write,
        cache_write_long=min(long_write, cache_write),
        output=integer(raw, "output_tokens"),
    )


_Pending = tuple[str, str | None, tuple[str, ...], tuple[str, ...], datetime | None]
_WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def _target(name: str, args: JSONObject) -> tuple[str | None, tuple[str, ...], tuple[str, ...]]:
    """Return ``(target, read_paths, write_paths)`` for one tool call."""
    key = _PATH_TOOLS.get(name)
    if key:
        path = string(args, key)
        if not path:
            return None, (), ()
        if name in _WRITE_TOOLS:
            return path, (), (path,)
        return path, (path,), ()
    if name == "Bash":
        command = string(args, "command")
        return command, read_paths(command) if command else (), ()
    for field in ("pattern", "description", "url", "query", "subagent_type"):
        value = string(args, field)
        if value:
            return value, (), ()
    return None, (), ()


class _Builder:
    """Accumulates one transcript. Sidechain lines (old inline subagents) go to a child."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.requests: dict[str, ModelCall] = {}
        self.pending: dict[str, _Pending] = {}

    def add_assistant(self, line: JSONObject, stamp: datetime | None) -> None:
        message = obj(line, "message")
        model = string(message, "model")
        if model == "<synthetic>":
            return
        key = string(message, "id") or string(line, "requestId") or string(line, "uuid") or ""
        usage = _usage(obj(message, "usage"))
        # One response is logged once per content block with the same usage; keep one copy.
        index = self.requests[key].index if key in self.requests else len(self.requests)
        self.requests[key] = ModelCall(index=index, timestamp=stamp, model=model, usage=usage)
        for block in items(message, "content"):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name = str(block.get("name") or "tool")
                target, reads, writes = _target(name, obj(block, "input"))
                self.pending[str(block.get("id") or "")] = (name, target, reads, writes, stamp)

    def add_user(self, line: JSONObject, stamp: datetime | None) -> None:
        message = obj(line, "message")
        content = message.get("content")
        if line.get("isCompactSummary"):
            self.mark_compaction()
            return
        if self.session.title is None and not line.get("isMeta"):
            text = first_text(content)
            if text and not text.lstrip().startswith("<"):
                self.session.title = " ".join(text.split())[:120]
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            call_id = str(block.get("tool_use_id") or "")
            name, target, reads, writes, started = self.pending.pop(
                call_id, ("tool", None, (), (), stamp)
            )
            self.session.tools.append(
                ToolCall(
                    call_id=call_id,
                    name=name,
                    target=target,
                    read_paths=reads,
                    write_paths=writes,
                    output_chars=text_length(block.get("content")),
                    next_call_index=len(self.requests),
                    timestamp=started,
                )
            )

    def mark_compaction(self) -> None:
        index = len(self.requests)
        if not self.session.compactions or self.session.compactions[-1] != index:
            self.session.compactions.append(index)

    def finish(self) -> Session:
        self.session.calls = sorted(self.requests.values(), key=lambda c: c.index)
        return self.session


def parse(path: Path, *, subagent: bool = False) -> Session:
    session = Session(
        agent=Agent.CLAUDE, id=path.stem, path=path, label=path.stem if subagent else None
    )
    main = _Builder(session)
    sidechain = _Builder(
        Session(agent=Agent.CLAUDE, id=f"{path.stem}:sidechain", path=path, label="Task subagents")
    )

    for line in iter_jsonl(path):
        stamp = parse_time(line.get("timestamp"))
        builder = sidechain if line.get("isSidechain") and not subagent else main
        if session.started_at is None and stamp:
            session.started_at = stamp
        if session.cwd is None:
            session.cwd = string(line, "cwd")
        if string(line, "sessionId") and not subagent:
            session.id = string(line, "sessionId") or session.id
        kind = line.get("type")
        if kind == "assistant":
            builder.add_assistant(line, stamp)
        elif kind == "user":
            builder.add_user(line, stamp)
        elif kind == "system" and line.get("subtype") == "compact_boundary":
            builder.mark_compaction()

    main.finish()
    inline = sidechain.finish()
    if inline.calls:
        inline.parent_id = session.id
        session.children.append(inline)
    for child_path in subagent_files(path):
        child = parse(child_path, subagent=True)
        child.parent_id = session.id
        session.children.append(child)
    return session

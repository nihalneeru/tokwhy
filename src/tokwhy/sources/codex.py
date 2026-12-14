"""Parser for Codex CLI rollout files (``~/.codex/sessions/**/rollout-*.jsonl``)."""

from __future__ import annotations

import json
import os
import re
import shlex
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from tokwhy.models import Agent, ModelCall, RateLimitSample, Session, ToolCall, Usage
from tokwhy.sources._json import (
    JSONObject,
    first_text,
    integer,
    items,
    iter_jsonl,
    number,
    obj,
    parse_time,
    string,
    text_length,
)
from tokwhy.sources._shell import read_paths

_Pending = tuple[str, str | None, tuple[str, ...], tuple[str, ...], datetime | None]

# User messages that Codex injects itself rather than the person typing them.
_INJECTED_PREFIXES = (
    "<environment_context>",
    "<user_instructions>",
    "# AGENTS.md",
    "<INSTRUCTIONS>",
)
_READ_TOOLS = {"read_file", "view_image"}
_PATCH_HEADER = re.compile(r"^\*\*\* (?:Update|Add) File: (.+)$", re.MULTILINE)


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


def session_files(home: Path | None = None) -> Iterator[Path]:
    """Yield every rollout file, newest first."""
    base = home or codex_home()
    found: dict[Path, Path] = {}
    for sub in ("sessions", "archived_sessions"):
        root = base / sub
        if not root.is_dir():
            continue
        # Codex compresses older rollouts to .jsonl.zst; prefer the plain file if both exist.
        for path in root.rglob("rollout-*.jsonl.zst"):
            found.setdefault(path.with_suffix(""), path)
        for path in root.rglob("rollout-*.jsonl"):
            found[path] = path
    yield from sorted(found.values(), key=lambda p: p.stat().st_mtime, reverse=True)


def _usage(raw: JSONObject) -> Usage:
    input_tokens = integer(raw, "input_tokens")
    cached = integer(raw, "cached_input_tokens") or integer(raw, "cache_read_input_tokens")
    cached = min(cached, input_tokens)
    return Usage(
        input=input_tokens,
        cached=cached,
        cache_write=min(integer(raw, "cache_write_input_tokens"), input_tokens - cached),
        output=integer(raw, "output_tokens"),
        reasoning=integer(raw, "reasoning_output_tokens"),
    )


def _diff(total: Usage, previous: Usage) -> Usage:
    return Usage(
        input=max(0, total.input - previous.input),
        cached=max(0, total.cached - previous.cached),
        cache_write=max(0, total.cache_write - previous.cache_write),
        output=max(0, total.output - previous.output),
        reasoning=max(0, total.reasoning - previous.reasoning),
    )


def subagent_of(source: object) -> tuple[str | None, str | None]:
    """Return ``(parent_id, label)`` from a ``session_meta.source`` value."""
    internal = source.get("internal") if isinstance(source, dict) else None
    if isinstance(internal, str):
        return None, f"internal {internal}"  # Codex's own background threads, e.g. guardian
    sub = obj(source, "subagent")
    if not sub:
        if isinstance(source, dict) and isinstance(source.get("subagent"), str):
            return None, str(source["subagent"])
        return None, None
    spawn = obj(sub, "thread_spawn")
    if spawn:
        label = string(spawn, "agent_role") or string(spawn, "agent_nickname")
        return string(spawn, "parent_thread_id"), label
    return None, next(iter(sub), None)


def _arguments(payload: JSONObject) -> JSONObject:
    raw = payload.get("arguments") or payload.get("input")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {"input": raw}
        return parsed if isinstance(parsed, dict) else {}
    return raw if isinstance(raw, dict) else {}


def _command(args: JSONObject) -> str | None:
    for key in ("cmd", "command"):
        value = args.get(key)
        if isinstance(value, str):
            return value
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            if len(value) == 3 and value[1] in {"-c", "-lc"}:
                return str(value[2])  # ["bash", "-lc", "<script>"]
            return shlex.join(value)
    return None


def _patched_paths(text: str) -> tuple[str, ...]:
    found = _PATCH_HEADER.findall(text)
    return tuple(path.strip() for path in found)


def _output_chars(payload: JSONObject) -> int:
    output = payload.get("output")
    if isinstance(output, str):
        # Newer Codex wraps shell output as a JSON string: {"output": "...", "metadata": {...}}.
        if output.startswith("{"):
            try:
                inner = json.loads(output)
            except json.JSONDecodeError:
                return len(output)
            if isinstance(inner, dict) and isinstance(inner.get("output"), str):
                return len(inner["output"])
        return len(output)
    return text_length(output)


def read_header(path: Path) -> JSONObject:
    """Return the ``session_meta`` payload without parsing the whole file."""
    for line in iter_jsonl(path):
        if line.get("type") == "session_meta":
            return obj(line, "payload")
        break
    return {}


def parse(path: Path) -> Session:
    """Parse one rollout file. Subagents are linked separately by :mod:`tokwhy.loader`."""
    session = Session(agent=Agent.CODEX, id=path.name.split(".")[0], path=path)
    model: str | None = None
    previous_total = Usage()
    pending: dict[str, _Pending] = {}

    for line in iter_jsonl(path):
        kind = line.get("type")
        payload = obj(line, "payload")
        stamp = parse_time(line.get("timestamp"))

        if kind == "session_meta":
            session.id = string(payload, "id") or session.id
            session.cwd = string(payload, "cwd")
            session.started_at = parse_time(payload.get("timestamp")) or stamp
            session.parent_id, session.label = subagent_of(payload.get("source"))
        elif kind == "turn_context":
            model = string(payload, "model") or model
        elif kind == "compacted":
            _mark_compaction(session)
        elif kind == "response_item":
            _response_item(session, payload, stamp, pending)
        elif kind == "event_msg":
            event = string(payload, "type")
            if event == "context_compacted":
                _mark_compaction(session)
            elif event == "token_count":
                previous_total = _token_count(session, payload, stamp, model, previous_total)
    return session


def _mark_compaction(session: Session) -> None:
    index = len(session.calls)
    if not session.compactions or session.compactions[-1] != index:
        session.compactions.append(index)


def _response_item(
    session: Session,
    payload: JSONObject,
    stamp: datetime | None,
    pending: dict[str, _Pending],
) -> None:
    item = string(payload, "type")
    if item == "message" and string(payload, "role") == "user" and session.title is None:
        for part in items(payload, "content"):
            text = first_text([part])
            if text and not text.lstrip().startswith(_INJECTED_PREFIXES):
                session.title = " ".join(text.split())[:120]
                break
    elif item in {"function_call", "custom_tool_call", "local_shell_call"}:
        call_id = string(payload, "call_id") or string(payload, "id") or ""
        name = string(payload, "name") or ("shell" if item == "local_shell_call" else "tool")
        args = _arguments(payload)
        if item == "local_shell_call":
            args = obj(payload, "action")
        command = _command(args)
        path = string(args, "path") or string(args, "file_path")
        paths: tuple[str, ...] = ()
        if command:
            paths = read_paths(command)
        elif path and name in _READ_TOOLS:
            paths = (path,)
        raw_input = payload.get("input") if item == "custom_tool_call" else command
        writes = _patched_paths(raw_input) if isinstance(raw_input, str) else ()
        pending[call_id] = (name, command or path, paths, writes, stamp)
    elif item in {"function_call_output", "custom_tool_call_output"}:
        call_id = string(payload, "call_id") or ""
        name, target, paths, writes, started = pending.pop(call_id, ("tool", None, (), (), stamp))
        session.tools.append(
            ToolCall(
                call_id=call_id,
                name=name,
                target=target,
                read_paths=paths,
                write_paths=writes,
                output_chars=_output_chars(payload),
                next_call_index=len(session.calls),
                timestamp=started,
            )
        )


def _token_count(
    session: Session,
    payload: JSONObject,
    stamp: datetime | None,
    model: str | None,
    previous_total: Usage,
) -> Usage:
    info = obj(payload, "info")
    limits = obj(payload, "rate_limits")
    if stamp and limits:
        for which in ("primary", "secondary"):
            window = obj(limits, which)
            percent = number(window, "used_percent")
            minutes = integer(window, "window_minutes")
            if percent is None or not minutes:
                continue
            session.rate_limits.append(
                RateLimitSample(
                    timestamp=stamp,
                    window_minutes=minutes,
                    used_percent=percent,
                    resets_at=parse_time(window.get("resets_at")),
                    session_id=session.id,
                    call_index=len(session.calls),
                    limit_id=string(limits, "limit_id") or "codex",
                )
            )
    if not info:
        return previous_total
    total = _usage(obj(info, "total_token_usage"))
    if total == previous_total:
        return previous_total  # Codex repeats the same reading; it is not a new request.
    last_raw = obj(info, "last_token_usage")
    usage = _usage(last_raw) if last_raw else _diff(total, previous_total)
    session.calls.append(
        ModelCall(index=len(session.calls), timestamp=stamp, model=model, usage=usage)
    )
    return total

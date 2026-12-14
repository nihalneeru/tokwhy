"""Strip prompts, folders, file names and commands from a session before sharing it.

Paths are replaced with stable aliases (``file-1.py``, ``file-2.ts``) so findings such
as re-reads still group correctly. Commands keep only the program name, flags and short
plain words such as ``run`` or ``test``.
"""

from __future__ import annotations

import dataclasses
import re
import shlex
from pathlib import Path, PurePosixPath

from tokwhy.models import Session, ToolCall

_PLAIN_WORD = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,11}$")
REDACTED_FOLDER = "<project>"
_TEXT_TOOLS = {"Grep", "Glob", "WebFetch", "WebSearch", "Task", "Agent"}


def _harmless(word: str) -> bool:
    """Flags, operators and short plain words like ``run`` or ``test`` are kept."""
    if word in {"&&", "||", "|", ";"}:
        return True
    return bool(_PLAIN_WORD.match(word.lstrip("-")))


class _Aliases:
    def __init__(self) -> None:
        self._paths: dict[str, str] = {}

    def path(self, path: str) -> str:
        if path not in self._paths:
            suffix = PurePosixPath(path).suffix
            safe_suffix = suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", suffix) else ""
            self._paths[path] = f"file-{len(self._paths) + 1}{safe_suffix}"
        return self._paths[path]

    def command(self, command: str, paths: tuple[str, ...]) -> str:
        try:
            words = shlex.split(command)
        except ValueError:
            words = command.split()
        out: list[str] = []
        for position, word in enumerate(words):
            if word in paths:
                out.append(self.path(word))
            elif position == 0:
                out.append(PurePosixPath(word).name or "…")
            elif _harmless(word):
                out.append(word)
            elif not out or out[-1] != "…":
                out.append("…")
        return " ".join(out)


def _tool(tool: ToolCall, aliases: _Aliases) -> ToolCall:
    reads = tuple(aliases.path(p) for p in tool.read_paths)
    writes = tuple(aliases.path(p) for p in tool.write_paths)
    target = tool.target
    if target is not None:
        if target in tool.read_paths or target in tool.write_paths:
            target = aliases.path(target)
        elif tool.name in _TEXT_TOOLS:
            target = None
        else:
            target = aliases.command(target, tool.read_paths + tool.write_paths)
    return dataclasses.replace(tool, target=target, read_paths=reads, write_paths=writes)


def redact(session: Session, aliases: _Aliases | None = None) -> Session:
    """Return a copy of ``session`` that is safe to paste into a public issue."""
    aliases = aliases or _Aliases()
    return dataclasses.replace(
        session,
        title=None,
        cwd=REDACTED_FOLDER,
        path=Path(session.path.name),
        tools=[_tool(tool, aliases) for tool in session.tools],
        label=None,
        children=[redact(child, aliases) for child in session.children],
    )

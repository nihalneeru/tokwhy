"""Find session files and load them with their subagents attached."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tokwhy.models import Agent, Session
from tokwhy.sources import claude, codex
from tokwhy.sources._json import string


class SessionNotFoundError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class Roots:
    codex: Path
    claude: Path

    @classmethod
    def default(cls) -> Roots:
        return cls(codex=codex.codex_home(), claude=claude.claude_home())


def _files(agent: Agent, roots: Roots) -> Iterator[Path]:
    if agent is Agent.CODEX:
        yield from codex.session_files(roots.codex)
    else:
        yield from claude.session_files(roots.claude)


def _agents(agent: Agent | None) -> list[Agent]:
    return [agent] if agent else [Agent.CODEX, Agent.CLAUDE]


def _codex_children(parent: Session, roots: Roots) -> list[Session]:
    children: list[Session] = []
    for path in codex.session_files(roots.codex):
        header = codex.read_header(path)
        parent_id, _ = codex.subagent_of(header.get("source"))
        if parent_id == parent.id and string(header, "id") != parent.id:
            child = codex.parse(path)
            child.children = _codex_children(child, roots)
            children.append(child)
    return children


def load(path: Path, roots: Roots | None = None) -> Session:
    """Parse a session file, guessing the agent from its location and contents."""
    roots = roots or Roots.default()
    if path.name.startswith("rollout-"):
        session = codex.parse(path)
        session.children = _codex_children(session, roots)
        return session
    return claude.parse(path)


def iter_sessions(agent: Agent | None, roots: Roots | None = None) -> Iterator[Path]:
    """Top-level session files, newest first per agent. Codex subagent threads are skipped."""
    roots = roots or Roots.default()
    paths: list[Path] = []
    for kind in _agents(agent):
        for path in _files(kind, roots):
            if kind is Agent.CODEX:
                parent_id, label = codex.subagent_of(codex.read_header(path).get("source"))
                if parent_id or label:
                    continue
            paths.append(path)
    yield from sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)


def find(spec: str, agent: Agent | None = None, roots: Roots | None = None) -> Session:
    """Resolve ``latest``, a file path, or a session id prefix to a loaded session."""
    roots = roots or Roots.default()
    candidate = Path(spec).expanduser()
    if candidate.is_file():
        return load(candidate, roots)
    paths: Iterable[Path] = iter_sessions(agent, roots)
    for path in paths:
        if spec == "latest" or spec in path.stem:
            return load(path, roots)
        if path.name.startswith("rollout-") and string(codex.read_header(path), "id") == spec:
            return load(path, roots)
    raise SessionNotFoundError(spec)


def load_recent(
    agent: Agent, span: timedelta, at: datetime | None = None, roots: Roots | None = None
) -> list[Session]:
    """Load every session (subagents included) written to within ``span`` before ``at``.

    With no ``at``, the span ends at the most recently written session file.
    """
    roots = roots or Roots.default()
    files = list(_files(agent, roots))
    if not files:
        return []
    if at is None:
        newest = max(p.stat().st_mtime for p in files)
        at = datetime.fromtimestamp(newest, tz=timezone.utc)
    cutoff = (at - span).timestamp()
    recent = [p for p in files if p.stat().st_mtime >= cutoff]
    parser = codex.parse if agent is Agent.CODEX else claude.parse
    return [parser(path) for path in recent]

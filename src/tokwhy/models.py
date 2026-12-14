"""Agent-neutral data model that every log parser produces."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from itertools import pairwise
from pathlib import Path


class Agent(str, Enum):
    CODEX = "codex"
    CLAUDE = "claude"


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens for one model request, normalised across agents.

    ``input`` is the full prompt size, so it includes ``cached`` and ``cache_write``.
    ``output`` includes ``reasoning``.
    """

    input: int = 0
    cached: int = 0
    cache_write: int = 0
    cache_write_long: int = 0
    """Part of ``cache_write`` stored with a 1-hour lifetime (Claude), which costs more."""
    output: int = 0
    reasoning: int = 0

    @property
    def fresh(self) -> int:
        """Prompt tokens that were neither read from nor written to the cache."""
        return max(0, self.input - self.cached - self.cache_write)

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input=self.input + other.input,
            cached=self.cached + other.cached,
            cache_write=self.cache_write + other.cache_write,
            cache_write_long=self.cache_write_long + other.cache_write_long,
            output=self.output + other.output,
            reasoning=self.reasoning + other.reasoning,
        )


@dataclass(frozen=True, slots=True)
class Weights:
    """Relative cost of each token kind, in units of one fresh input token.

    These approximate list-price ratios. They rank causes; they are not a bill.
    """

    fresh: float = 1.0
    cached: float = 0.1
    cache_write: float = 1.25
    cache_write_long: float = 2.0
    output: float = 8.0

    def cost(self, usage: Usage) -> float:
        return (
            usage.fresh * self.fresh
            + usage.cached * self.cached
            + (usage.cache_write - usage.cache_write_long) * self.cache_write
            + usage.cache_write_long * self.cache_write_long
            + usage.output * self.output
        )


WEIGHTS: dict[Agent, Weights] = {
    Agent.CODEX: Weights(fresh=1.0, cached=0.1, cache_write=1.0, output=8.0),
    Agent.CLAUDE: Weights(fresh=1.0, cached=0.1, cache_write=1.25, output=5.0),
}


@dataclass(frozen=True, slots=True)
class ModelCall:
    """One request to the model."""

    index: int
    timestamp: datetime | None
    model: str | None
    usage: Usage


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool the agent ran, and what its result added to the context."""

    call_id: str
    name: str
    target: str | None
    """A file path or shell command, when one can be read from the arguments."""
    read_paths: tuple[str, ...]
    """Files whose contents this call put into the context."""
    write_paths: tuple[str, ...]
    """Files this call changed."""
    output_chars: int
    next_call_index: int
    """Index of the first model request that saw this result."""
    timestamp: datetime | None

    @property
    def est_tokens(self) -> int:
        return self.output_chars // 4


@dataclass(frozen=True, slots=True)
class RateLimitSample:
    """A usage-limit reading the agent logged (Codex only)."""

    timestamp: datetime
    window_minutes: int
    used_percent: float
    resets_at: datetime | None
    session_id: str
    call_index: int
    limit_id: str = "codex"
    """Codex can meter several limits (e.g. ``codex``, ``codex_other``)."""


@dataclass(slots=True)
class Session:
    agent: Agent
    id: str
    path: Path
    cwd: str | None = None
    started_at: datetime | None = None
    title: str | None = None
    calls: list[ModelCall] = field(default_factory=list)
    tools: list[ToolCall] = field(default_factory=list)
    compactions: list[int] = field(default_factory=list)
    """Indices of the first model request after each compaction."""
    rate_limits: list[RateLimitSample] = field(default_factory=list)
    parent_id: str | None = None
    label: str | None = None
    """For a subagent, its role or description."""
    children: list[Session] = field(default_factory=list)

    @property
    def usage(self) -> Usage:
        total = Usage()
        for call in self.calls:
            total = total + call.usage
        return total

    @property
    def total_usage(self) -> Usage:
        """Usage of this session plus all of its subagents."""
        total = self.usage
        for child in self.children:
            total = total + child.total_usage
        return total

    @property
    def models(self) -> list[str]:
        seen: dict[str, None] = {}
        for call in self.calls:
            if call.model:
                seen[call.model] = None
        return list(seen)

    @property
    def active_time(self) -> timedelta:
        """Time spent working, counting gaps of up to 30 minutes between requests."""
        stamps = sorted(c.timestamp for c in self.calls if c.timestamp)
        gaps = (b - a for a, b in pairwise(stamps))
        return sum((g for g in gaps if g <= timedelta(minutes=30)), timedelta())

    @property
    def cache_ttl(self) -> timedelta:
        """How long a cached prompt prefix survives between requests."""
        if self.agent is Agent.CLAUDE:
            if any(c.usage.cache_write_long for c in self.calls):
                return timedelta(hours=1)
            return timedelta(minutes=5)
        return timedelta(minutes=10)

    @property
    def ended_at(self) -> datetime | None:
        stamps = [c.timestamp for c in self.calls if c.timestamp]
        return max(stamps) if stamps else self.started_at

    def weighted(self, include_children: bool = True) -> float:
        own = WEIGHTS[self.agent].cost(self.usage)
        if include_children:
            own += sum(child.weighted() for child in self.children)
        return own

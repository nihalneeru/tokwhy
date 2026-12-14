"""Name the causes that used up one session's tokens.

Every finding carries a cost in *weighted tokens*: token counts scaled by
:class:`tokwhy.models.Weights` so that cached input, fresh input and output can be
compared on one axis. Findings can overlap (a re-read file is also a large tool
result), so their shares are not meant to add up to 100%.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from enum import Enum

from tokwhy.models import WEIGHTS, Agent, ModelCall, Session, ToolCall, Usage

BIG_RESULT_TOKENS = 2_000
MIN_MISS_TOKENS = 2_000
RESUMED_GAP = timedelta(hours=1)


class Kind(str, Enum):
    CARRIED = "carried_results"
    REREADS = "rereads"
    CACHE_MISSES = "cache_misses"
    BASE_PROMPT = "base_prompt"
    HISTORY = "history"
    SUBAGENTS = "subagents"
    OUTPUT = "output"


@dataclass(frozen=True, slots=True)
class Finding:
    kind: Kind
    title: str
    weighted: float
    details: tuple[str, ...]
    fix: str
    share: float = 0.0


@dataclass(frozen=True, slots=True)
class Explanation:
    session: Session
    usage: Usage
    """Usage of the main thread only."""
    weighted_total: float
    breakdown: dict[str, float]
    """Non-overlapping weighted split of the session, including its subagents."""
    peak_context: int
    findings: list[Finding] = field(default_factory=list)


def fmt_tokens(count: float) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}k"
    return f"{count:.0f}"


def plural(count: int, noun: str, many: str | None = None) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {many or noun + 's'}"


def _short(text: str | None, width: int = 60) -> str:
    if not text:
        return "(unknown)"
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _input_weight(session: Session) -> float:
    """Average weight of one prompt token in this session, given its cache hit rate."""
    usage = session.usage
    if not usage.input:
        return WEIGHTS[session.agent].cached
    weights = WEIGHTS[session.agent]
    prompt_only = Usage(input=usage.input, cached=usage.cached, cache_write=usage.cache_write)
    return weights.cost(prompt_only) / usage.input


def _carry_count(session: Session, tool: ToolCall) -> int:
    """How many requests re-sent this tool result before a compaction dropped it."""
    end = len(session.calls)
    for boundary in session.compactions:
        if boundary > tool.next_call_index:
            end = boundary
            break
    return max(0, end - tool.next_call_index)


def _carried(session: Session) -> Finding | None:
    weight = _input_weight(session)
    groups: dict[tuple[str, str | None], list[tuple[ToolCall, int]]] = defaultdict(list)
    for tool in session.tools:
        if tool.est_tokens >= BIG_RESULT_TOKENS:
            groups[(tool.name, tool.target)].append((tool, _carry_count(session, tool)))
    if not groups:
        return None

    def resent(rows: list[tuple[ToolCall, int]]) -> int:
        return sum(tool.est_tokens * times for tool, times in rows)

    ranked = sorted(groups.items(), key=lambda kv: resent(kv[1]), reverse=True)
    details = []
    for (name, target), rows in ranked[:5]:
        size = max(tool.est_tokens for tool, _ in rows)
        runs = f", run {len(rows)}x" if len(rows) > 1 else ""
        details.append(
            f"{name} {_short(target)}: up to ~{fmt_tokens(size)} tokens{runs}, "
            f"re-sent as ~{fmt_tokens(resent(rows))} input over later requests"
        )
    count = sum(len(rows) for rows in groups.values())
    return Finding(
        kind=Kind.CARRIED,
        title=f"{plural(count, 'large tool result')} stayed in context and were re-sent "
        "with every later request",
        weighted=sum(resent(rows) for rows in groups.values()) * weight,
        details=tuple(details),
        fix="Ask for narrower output (line ranges, `head`, `rg -l`, quiet test flags), "
        "or compact after big dumps.",
    )


def _norm(path: str) -> str:
    return path[2:] if path.startswith("./") else path


def _rereads(session: Session) -> Finding | None:
    weight = _input_weight(session)
    reads: dict[str, list[int]] = defaultdict(list)
    last_write: dict[str, int] = {}
    repeats: dict[str, list[ToolCall]] = defaultdict(list)
    for position, tool in enumerate(session.tools):
        for path in map(_norm, tool.write_paths):
            last_write[path] = position
        for path in map(_norm, tool.read_paths):
            earlier = reads[path]
            if earlier and last_write.get(path, -1) < earlier[-1]:
                repeats[path].append(tool)
            earlier.append(position)
    if not repeats:
        return None
    rows = sorted(
        (
            (
                sum(t.est_tokens * (1 + _carry_count(session, t)) for t in extra) * weight,
                path,
                len(reads[path]),
                sum(t.est_tokens for t in extra),
            )
            for path, extra in repeats.items()
        ),
        reverse=True,
    )
    count = sum(len(extra) for extra in repeats.values())
    return Finding(
        kind=Kind.REREADS,
        title=f"{plural(count, 're-read')} of {plural(len(rows), 'file')} that had not changed",
        weighted=sum(row[0] for row in rows),
        details=tuple(
            f"{_short(path)}: read {reads_n}x, ~{fmt_tokens(extra)} tokens of repeats"
            for _, path, reads_n, extra in rows[:5]
        ),
        fix="Point the agent at the lines it needs, or keep key files summarised in AGENTS.md / "
        "CLAUDE.md so it does not reopen them.",
    )


def _duration(gap: timedelta) -> str:
    minutes = gap.total_seconds() / 60
    if minutes < 90:
        return f"{minutes:.0f} min"
    if minutes < 48 * 60:
        return f"{minutes / 60:.0f} h"
    return f"{minutes / 1440:.0f} days"


def _miss_cause(session: Session, previous: ModelCall, call: ModelCall) -> str:
    if call.index in session.compactions:
        return "context was compacted"
    if previous.model and call.model and previous.model != call.model:
        return "model switched"
    if previous.timestamp and call.timestamp:
        gap = call.timestamp - previous.timestamp
        if gap > RESUMED_GAP:
            return "session resumed after a break of over 1 h"
        if gap > session.cache_ttl:
            return f"idle longer than the {_duration(session.cache_ttl)} cache lifetime"
    return "start of the prompt changed"


def _cache_misses(session: Session) -> Finding | None:
    weights = WEIGHTS[session.agent]
    full_price = weights.cache_write if session.agent is Agent.CLAUDE else weights.fresh
    causes: dict[str, list[int]] = defaultdict(list)
    for previous, call in zip(session.calls, session.calls[1:], strict=False):
        # Everything the previous request sent should have been a cache hit this time.
        missed = min(previous.usage.input, call.usage.input) - call.usage.cached
        if missed >= MIN_MISS_TOKENS:
            causes[_miss_cause(session, previous, call)].append(missed)
    if not causes:
        return None
    total = sum(sum(values) for values in causes.values())
    count = sum(len(values) for values in causes.values())
    ranked = sorted(causes.items(), key=lambda kv: sum(kv[1]), reverse=True)
    return Finding(
        kind=Kind.CACHE_MISSES,
        title=f"{plural(count, 'cache miss', 'cache misses')} re-processed "
        f"~{fmt_tokens(total)} prompt tokens at full price",
        weighted=total * (full_price - weights.cached),
        details=tuple(
            f"{cause}: {plural(len(values), 'request')}, ~{fmt_tokens(sum(values))} tokens"
            for cause, values in ranked
        ),
        fix="Avoid long pauses mid-task, keep one model per session, and do not edit "
        "instruction files while a session runs.",
    )


def _base_size(session: Session) -> int:
    """Smallest prompt in the session: system prompt, tool schemas and instruction files."""
    return min((c.usage.input for c in session.calls if c.usage.input), default=0)


def _base_prompt(session: Session) -> Finding | None:
    base = _base_size(session)
    if not base:
        return None
    return Finding(
        kind=Kind.BASE_PROMPT,
        title=f"A ~{fmt_tokens(base)}-token fixed prompt was re-sent with all "
        f"{plural(len(session.calls), 'request')}",
        weighted=base * len(session.calls) * _input_weight(session),
        details=(
            "this is the system prompt, tool and MCP schemas, skills and instruction files "
            "(AGENTS.md / CLAUDE.md), plus the first message",
        ),
        fix="Turn off MCP servers and skills the task does not need, and keep instruction "
        "files short.",
    )


def _history(session: Session) -> Finding | None:
    base = _base_size(session)
    growth = [c.usage.input - base for c in session.calls]
    if not any(growth):
        return None
    peak = max(growth)
    details = [
        f"on average each request carried ~{fmt_tokens(sum(growth) / len(growth))} tokens "
        f"of history, peaking at ~{fmt_tokens(peak)}",
    ]
    big = next((c for c in session.calls if c.usage.input >= 100_000), None)
    if big:
        details.append(f"the prompt passed 100k tokens at request {big.index + 1}")
    details.append(f"{plural(len(session.compactions), 'compaction')} trimmed it")
    return Finding(
        kind=Kind.HISTORY,
        title=f"Conversation history grew to ~{fmt_tokens(peak)} tokens and was re-sent "
        "with every request",
        weighted=sum(growth) * _input_weight(session),
        details=tuple(details),
        fix="Start a fresh session for each task, or compact once a subtask is done.",
    )


def _subagent_name(child: Session) -> str:
    label = child.label or ""
    if label and not label.startswith("agent-"):
        return f'{_short(label, 30)} "{_short(child.title, 50)}"'
    return f'"{_short(child.title, 70)}"'


def _subagents(session: Session) -> Finding | None:
    if not session.children:
        return None
    rows = sorted(session.children, key=lambda c: c.weighted(), reverse=True)
    return Finding(
        kind=Kind.SUBAGENTS,
        title=f"Subagents: {plural(len(rows), 'subagent')} with separate contexts",
        weighted=sum(child.weighted() for child in rows),
        details=tuple(
            f"{_subagent_name(child)}: {plural(len(child.calls), 'request')}, "
            f"{fmt_tokens(child.total_usage.input)} input"
            for child in rows[:5]
        ),
        fix="Give subagents narrow tasks, and do not fan out for work one thread can do.",
    )


def _output(session: Session) -> Finding | None:
    usage = session.usage
    weighted = usage.output * WEIGHTS[session.agent].output
    if not usage.output:
        return None
    details = [f"{fmt_tokens(usage.output)} output tokens over {len(session.calls)} requests"]
    if usage.reasoning:
        details.append(
            f"{fmt_tokens(usage.reasoning)} of them were reasoning "
            f"({usage.reasoning * 100 // max(usage.output, 1)}%)"
        )
    return Finding(
        kind=Kind.OUTPUT,
        title="Output and reasoning tokens",
        weighted=weighted,
        details=tuple(details),
        fix="Lower reasoning effort for routine steps.",
    )


def explain(session: Session) -> Explanation:
    weights = WEIGHTS[session.agent]
    usage = session.usage
    breakdown = {
        "fresh input": usage.fresh * weights.fresh,
        "cache writes": usage.cache_write * weights.cache_write,
        "cached input": usage.cached * weights.cached,
        "output": usage.output * weights.output,
        "subagents": sum(child.weighted() for child in session.children),
    }
    total = sum(breakdown.values())
    candidates = [
        _carried(session),
        _rereads(session),
        _cache_misses(session),
        _base_prompt(session),
        _history(session),
        _subagents(session),
        _output(session),
    ]
    findings = sorted(
        (
            Finding(
                kind=f.kind,
                title=f.title,
                weighted=f.weighted,
                details=f.details,
                fix=f.fix,
                share=f.weighted / total if total else 0.0,
            )
            for f in candidates
            if f is not None and f.weighted > 0
        ),
        key=lambda f: f.weighted,
        reverse=True,
    )
    return Explanation(
        session=session,
        usage=usage,
        weighted_total=total,
        breakdown={k: v for k, v in breakdown.items() if v},
        peak_context=max((c.usage.input for c in session.calls), default=0),
        findings=findings,
    )

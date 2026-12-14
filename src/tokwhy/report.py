"""Render explanations for the terminal, as Markdown, or as JSON."""

from __future__ import annotations

import json
import textwrap
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from tokwhy.analysis.explain import Explanation, Finding, fmt_tokens, plural
from tokwhy.analysis.limit import LimitReport
from tokwhy.models import Session
from tokwhy.redact import REDACTED_FOLDER
from tokwhy.style import PLAIN, Style

MINOR_SHARE = 0.01
DETAILS_SHOWN = 3
WIDTH = 88
NOTE = "Shares are estimates from list-price ratios. Causes overlap, so they do not add up to 100%."


# ---------------------------------------------------------------- small helpers


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width, break_on_hyphens=False, break_long_words=False) or [""]


def _when(stamp: datetime | None) -> str:
    return stamp.astimezone().strftime("%b %d, %H:%M") if stamp else "?"


def _hm(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def duration(session: Session) -> str:
    """``1h23m`` for a single sitting, ``2h10m active over 9 days`` for a resumed one."""
    if not (session.started_at and session.ended_at):
        return "unknown duration"
    span = session.ended_at - session.started_at
    active = session.active_time
    if span - active > timedelta(hours=1):
        days = span.total_seconds() / 86400
        over = f"{days:.0f} days" if days >= 1.5 else _hm(span)
        return f"{_hm(active)} active over {over}"
    return _hm(span)


def _home(path: str | None) -> str:
    if not path:
        return "?"
    if path == REDACTED_FOLDER:
        return path
    home = str(Path.home())
    return "~" + path[len(home) :] if path.startswith(home) else path


def _clip(text: str | None, width: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _short_id(session: Session) -> str:
    """Last 8 characters of the id. Codex ids are UUIDv7, so their start is a timestamp
    that sessions from the same minute share; the end is random."""
    return session.id.split(":")[0][-8:]


def summary(result: Explanation) -> str:
    """One sentence naming the biggest causes."""
    top = [f for f in result.findings if f.share >= 0.1][:2]
    if not top:
        return "no single cause stood out; the cost is spread thin."
    parts = [f"{f.phrase} ({f.share * 100:.0f}%)" for f in top]
    return "most of the cost came from " + " and ".join(parts) + "."


def _split(result: Explanation) -> tuple[list[Finding], list[Finding]]:
    major = [f for f in result.findings if f.share >= MINOR_SHARE]
    minor = [f for f in result.findings if f.share < MINOR_SHARE]
    return major, minor


def _breakdown(result: Explanation) -> list[tuple[str, float]]:
    total = result.weighted_total or 1.0
    rows = sorted(result.breakdown.items(), key=lambda kv: kv[1], reverse=True)
    return [(name, value / total) for name, value in rows if value / total >= 0.005]


def _stats(result: Explanation) -> str:
    usage = result.usage
    hit = usage.cached * 100 // usage.input if usage.input else 0
    return (
        f"{fmt_tokens(usage.input)} input · {hit}% cached · {fmt_tokens(usage.output)} output · "
        f"peak context {fmt_tokens(result.peak_context)}"
    )


# ---------------------------------------------------------------- terminal


def explanation_text(result: Explanation, style: Style = PLAIN, full: bool = False) -> str:
    s = result.session
    out = [
        f"{style('tokwhy', 'bold', 'cyan')}  {s.agent.value.title()} session "
        f"{style(_short_id(s), 'bold')}   {style(_home(s.cwd), 'dim')}",
    ]
    if s.title:
        out.append(style(f'"{_clip(s.title, WIDTH - 2)}"', "dim"))
    out += [
        f"{', '.join(s.models) or 'unknown model'} · {duration(s)} · "
        f"{plural(len(s.calls), 'request')} · {_when(s.started_at)}",
        _stats(result),
        "",
    ]
    wrapped = _wrap(summary(result), WIDTH - 10)
    out.append(style("In short: ", "bold") + wrapped[0])
    out += ["          " + line for line in wrapped[1:]]

    out += ["", style("WHERE THE COST WENT", "bold")]
    for name, fraction in _breakdown(result):
        out.append(f"  {name:13} {style.bar(fraction)} {style.share(fraction)}")

    major, minor = _split(result)
    out += ["", style("WHY", "bold") + style("  biggest first", "dim")]
    if not major:
        out.append("  Nothing stood out.")
    for number, finding in enumerate(major, 1):
        head = f"{finding.headline}"
        pad = max(1, WIDTH - 18 - len(head))
        out.append(
            f" {style(str(number), 'bold'):>2}  {style(head, 'bold')}{' ' * pad}"
            f"{style.share(finding.share)}  {style.bar(finding.share, 10)}"
        )
        for line in _wrap(finding.title + ".", WIDTH - 5):
            out.append("     " + line)
        details = finding.details if full else finding.details[:DETAILS_SHOWN]
        for detail in details:
            lines = _wrap(detail, WIDTH - 7)
            out.append(style("     · " + lines[0], "dim"))
            out += [style("       " + line, "dim") for line in lines[1:]]
        hidden = len(finding.details) - len(details)
        if hidden:
            out.append(style(f"     · {hidden} more (use --full)", "dim"))
        fix = _wrap(finding.fix, WIDTH - 7)
        out.append(style("     → " + fix[0], "green"))
        out += [style("       " + line, "green") for line in fix[1:]]
        out.append("")
    if minor:
        out.append(style("Also, under 1% each: ", "dim") + "; ".join(f.title for f in minor) + ".")
        out.append("")
    out.append(style(NOTE, "dim"))
    return "\n".join(out)


def session_header() -> str:
    return f"{'AGENT':6}  {'ID':8}  {'STARTED':13}  {'REQS':>5}  {'INPUT':>6}  {'FOLDER':26}  TASK"


def session_line(session: Session, style: Style = PLAIN) -> str:
    return (
        f"{session.agent.value:6}  {style(_short_id(session), 'bold')}  "
        f"{_when(session.started_at):13}  {len(session.calls):5}  "
        f"{fmt_tokens(session.total_usage.input):>6}  "
        f"{style(_clip(_home(session.cwd), 26).ljust(26), 'dim')}  {_clip(session.title, 44)}"
    )


def limit_text(report: LimitReport, style: Style = PLAIN) -> str:
    label = "5-hour" if report.window.value == "5h" else "Weekly"
    out = [
        f"{style('tokwhy', 'bold', 'cyan')}  {label} limit window  "
        f"{_when(report.start)} → {_when(report.end)}",
    ]
    if report.measured and report.used_percent is not None:
        used = report.used_percent / 100
        out.append(f"Used {style(f'{report.used_percent:.0f}%', 'bold')}  {style.bar(used, 30)}")
    else:
        out.append(
            style("This agent logs no limit readings; shares are estimated from tokens.", "dim")
        )
    out += ["", style("WHO USED IT", "bold")]
    total_weighted = sum(row.weighted for row in report.rows) or 1.0
    for row in report.rows:
        if row.percent is not None:
            share = f"{row.percent:5.1f} pts"
            fraction = row.percent / 100
        else:
            fraction = row.weighted / total_weighted
            share = f"{fraction * 100:5.0f}%   "
        out.append(
            f"  {style(share, 'bold')}  {style.bar(fraction, 12)}  "
            f"{_short_id(row.session)}  {plural(row.requests, 'request'):>12}  "
            f"{_clip(row.session.title, 40)}"
        )
    if report.before_first:
        out.append(
            f"  {style(f'{report.before_first:5.1f} pts', 'dim')}  "
            f"{style.bar(report.before_first / 100, 12)}  "
            + style("already used before the first logged request (web, other devices)", "dim")
        )
    if report.rows:
        out += ["", style(f"Next: tokwhy explain {_short_id(report.rows[0].session)}", "green")]
    return "\n".join(out)


# ---------------------------------------------------------------- markdown


def explanation_markdown(result: Explanation) -> str:
    s = result.session
    out = [
        f"## Why {s.agent.value.title()} session `{_short_id(s)}` used its tokens",
        "",
    ]
    if s.title:
        out += [f"> {_clip(s.title, 200)}", ""]
    out += [
        f"`{_home(s.cwd)}` · {', '.join(s.models) or 'unknown model'} · {duration(s)} · "
        f"{plural(len(s.calls), 'request')}  ",
        _stats(result),
        "",
        f"**In short:** {summary(result)}",
        "",
        "### Where the cost went",
        "",
        "| Part | Share |",
        "| --- | ---: |",
    ]
    out += [f"| {name} | {fraction * 100:.0f}% |" for name, fraction in _breakdown(result)]
    major, minor = _split(result)
    out += ["", "### Why", ""]
    for number, finding in enumerate(major, 1):
        out.append(f"{number}. **{finding.headline}** ({finding.share * 100:.0f}%)  ")
        out.append(f"   {finding.title}.")
        out += [f"   - {detail}" for detail in finding.details]
        out += [f"   - *Fix:* {finding.fix}", ""]
    if minor:
        out += ["Also, under 1% each: " + "; ".join(f.title for f in minor) + ".", ""]
    out.append(f"<sub>{NOTE} Made with tokwhy.</sub>")
    return "\n".join(out)


# ---------------------------------------------------------------- json


def _session_json(session: Session) -> dict[str, Any]:
    usage = session.total_usage
    return {
        "agent": session.agent.value,
        "id": session.id,
        "path": str(session.path),
        "cwd": session.cwd,
        "title": session.title,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "requests": len(session.calls),
        "input_tokens": usage.input,
        "cached_tokens": usage.cached,
        "output_tokens": usage.output,
    }


def explanation_json(result: Explanation) -> str:
    data = {
        "session": _session_json(result.session),
        "summary": summary(result),
        "peak_context": result.peak_context,
        "weighted_total": round(result.weighted_total),
        "breakdown": {k: round(v) for k, v in result.breakdown.items()},
        "findings": [
            {
                "kind": f.kind.value,
                "headline": f.headline,
                "title": f.title,
                "share": round(f.share, 4),
                "weighted": round(f.weighted),
                "details": list(f.details),
                "fix": f.fix,
            }
            for f in result.findings
        ],
    }
    return json.dumps(data, indent=2)


def limit_json(report: LimitReport) -> str:
    data = {
        "window": report.window.value,
        "start": report.start.isoformat(),
        "end": report.end.isoformat(),
        "used_percent": report.used_percent,
        "before_first_logged_request": report.before_first,
        "sessions": [
            {**_session_json(r.session), "percent": r.percent, "weighted": round(r.weighted)}
            for r in report.rows
        ],
    }
    return json.dumps(data, indent=2)

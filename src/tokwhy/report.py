"""Render explanations as plain text or JSON."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from tokwhy.analysis.explain import Explanation, fmt_tokens, plural
from tokwhy.analysis.limit import LimitReport
from tokwhy.models import Session


def _when(stamp: datetime | None) -> str:
    return stamp.astimezone().strftime("%Y-%m-%d %H:%M") if stamp else "?"


MINOR_SHARE = 0.01


def _hm(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def _duration(session: Session) -> str:
    if not (session.started_at and session.ended_at):
        return ""
    span = session.ended_at - session.started_at
    active = session.active_time
    if span - active > timedelta(hours=1):
        days = span.total_seconds() / 86400
        over = f"{days:.0f} days" if days >= 1.5 else _hm(span)
        return f", {_hm(active)} active over {over}"
    return f" ({_hm(span)})"


def _home(path: str | None) -> str:
    if not path:
        return "?"
    home = str(Path.home())
    return "~" + path[len(home) :] if path.startswith(home) else path


def _pct(part: float, whole: float) -> str:
    return f"{part * 100 / whole:4.0f}%" if whole else "   -"


def session_line(session: Session) -> str:
    title = session.title or ""
    return (
        f"{session.agent.value:6} {session.id[:13]:13}  {_when(session.started_at)}  "
        f"{len(session.calls):4} req  {fmt_tokens(session.total_usage.input):>6} in  "
        f"{_home(session.cwd)[:28]:28}  {title[:50]}"
    )


def explanation_text(result: Explanation) -> str:
    s = result.session
    usage = result.usage
    hit = usage.cached * 100 // usage.input if usage.input else 0
    lines = [
        f"{s.agent.value.title()} session {s.id}",
        f"{_home(s.cwd)} · {', '.join(s.models) or 'unknown model'} · "
        f"{_when(s.started_at)}{_duration(s)}",
    ]
    if s.title:
        lines.append(f'"{s.title}"')
    lines += [
        f"{len(s.calls)} requests · {fmt_tokens(usage.input)} input ({hit}% cached) · "
        f"{fmt_tokens(usage.output)} output · peak context {fmt_tokens(result.peak_context)} · "
        f"{plural(len(s.compactions), 'compaction')}",
        "",
        "Where it went (cost-weighted)",
    ]
    for name, value in sorted(result.breakdown.items(), key=lambda kv: kv[1], reverse=True):
        if result.weighted_total and value / result.weighted_total < 0.005:
            continue
        lines.append(f"  {name:14} {_pct(value, result.weighted_total)}")
    lines += ["", "Why"]
    major = [f for f in result.findings if f.share >= MINOR_SHARE]
    minor = [f for f in result.findings if f.share < MINOR_SHARE]
    if not major:
        lines.append("  Nothing stood out.")
    for number, finding in enumerate(major, 1):
        lines.append(f"{number}. {finding.title}  [~{finding.share * 100:.0f}% of cost]")
        lines += [f"   - {detail}" for detail in finding.details]
        lines.append(f"   fix: {finding.fix}")
    if minor:
        lines.append("Minor (under 1% each): " + "; ".join(f.title for f in minor))
    lines += [
        "",
        "Shares are estimates from list-price ratios, and causes overlap, "
        "so they do not add up to 100%.",
    ]
    return "\n".join(lines)


def limit_text(report: LimitReport) -> str:
    label = "5-hour" if report.window.value == "5h" else "Weekly"
    lines = [f"{label} limit window {_when(report.start)} → {_when(report.end)}"]
    if report.measured:
        lines.append(f"Used {report.used_percent:.0f}% of the limit in this window.")
    else:
        lines.append("This agent logs no limit readings; shares are estimated from tokens.")
    total = sum(row.weighted for row in report.rows)
    lines.append("")
    for row in report.rows:
        share = f"{row.percent:5.1f} pts" if row.percent is not None else _pct(row.weighted, total)
        lines.append(
            f"  {share}  {row.session.id[:13]:13}  {row.requests:4} req  "
            f"{_home(row.session.cwd)[:28]:28}  {(row.session.title or '')[:50]}"
        )
    if report.rows:
        lines += ["", f"Run `tokwhy explain {report.rows[0].session.id}` to see why."]
    return "\n".join(lines)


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
        "peak_context": result.peak_context,
        "weighted_total": round(result.weighted_total),
        "breakdown": {k: round(v) for k, v in result.breakdown.items()},
        "findings": [
            {
                "kind": f.kind.value,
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
        "sessions": [
            {**_session_json(r.session), "percent": r.percent, "weighted": round(r.weighted)}
            for r in report.rows
        ],
    }
    return json.dumps(data, indent=2)

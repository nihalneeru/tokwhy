"""Command-line entry point: ``tokwhy list | explain | limit``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from itertools import islice

from tokwhy import __version__, loader, report
from tokwhy.analysis import explain, explain_limit
from tokwhy.analysis.limit import Window
from tokwhy.models import Agent


def _agent(value: str) -> Agent | None:
    return None if value == "all" else Agent(value)


def _time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.astimezone(timezone.utc)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tokwhy",
        description="Explain why a Codex or Claude Code session used up its tokens.",
    )
    parser.add_argument("--version", action="version", version=f"tokwhy {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="list recent sessions")
    listing.add_argument("--agent", choices=["codex", "claude", "all"], default="all")
    listing.add_argument("-n", "--limit", type=int, default=20)

    why = commands.add_parser("explain", help="explain what used up one session's tokens")
    why.add_argument("session", nargs="?", default="latest", help="id, id prefix, path or 'latest'")
    why.add_argument("--agent", choices=["codex", "claude", "all"], default="all")
    why.add_argument("--json", action="store_true", help="print JSON")

    limit = commands.add_parser("limit", help="explain which sessions used up a limit window")
    limit.add_argument("--agent", choices=["codex", "claude"], default="codex")
    limit.add_argument("--weekly", action="store_true", help="use the weekly window")
    limit.add_argument("--at", type=_time, help="a time inside the window (ISO 8601)")
    limit.add_argument("--json", action="store_true", help="print JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "list":
            paths = islice(loader.iter_sessions(_agent(args.agent)), args.limit)
            for path in paths:
                print(report.session_line(loader.load(path)))
            return 0
        if args.command == "explain":
            result = explain(loader.find(args.session, _agent(args.agent)))
            print(report.explanation_json(result) if args.json else report.explanation_text(result))
            return 0
        window = Window.WEEKLY if args.weekly else Window.SHORT
        sessions = loader.load_recent(Agent(args.agent), window.length, args.at)
        limit_report = explain_limit(sessions, window, args.at)
        if limit_report is None:
            print("No sessions found in that window.", file=sys.stderr)
            return 1
        print(report.limit_json(limit_report) if args.json else report.limit_text(limit_report))
        return 0
    except loader.SessionNotFoundError as error:
        print(f"tokwhy: no session matches {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

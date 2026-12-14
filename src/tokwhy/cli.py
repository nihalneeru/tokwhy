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
from tokwhy.redact import redact
from tokwhy.style import PLAIN, Style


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
    parser.add_argument("--no-color", action="store_true", help="disable colour")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="list recent sessions")
    listing.add_argument("--agent", choices=["codex", "claude", "all"], default="all")
    listing.add_argument("-n", "--limit", type=int, default=20)

    why = commands.add_parser("explain", help="explain what used up one session's tokens")
    why.add_argument("session", nargs="?", default="latest", help="id, id prefix, path or 'latest'")
    why.add_argument("--agent", choices=["codex", "claude", "all"], default="all")
    output = why.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print JSON")
    output.add_argument("--markdown", "--md", action="store_true", help="print a Markdown report")
    why.add_argument("--full", action="store_true", help="show every detail line")
    why.add_argument(
        "--redact",
        action="store_true",
        help="hide prompts, folders, file names and commands (for sharing)",
    )

    limit = commands.add_parser("limit", help="explain which sessions used up a limit window")
    limit.add_argument("--agent", choices=["codex", "claude"], default="codex")
    limit.add_argument("--weekly", action="store_true", help="use the weekly window")
    limit.add_argument("--at", type=_time, help="a time inside the window (ISO 8601)")
    limit.add_argument("--json", action="store_true", help="print JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        # Bars and arrows are Unicode; never crash on a console that cannot show them.
        sys.stdout.reconfigure(errors="replace")
    style = PLAIN if args.no_color else Style.auto()
    try:
        if args.command == "list":
            paths = list(islice(loader.iter_sessions(_agent(args.agent)), args.limit))
            if not paths:
                print("No sessions found in ~/.codex or ~/.claude.", file=sys.stderr)
                return 1
            print(style(report.session_header(), "dim"))
            for path in paths:
                print(report.session_line(loader.load(path), style))
            return 0
        if args.command == "explain":
            session = loader.find(args.session, _agent(args.agent))
            result = explain(redact(session) if args.redact else session)
            if args.json:
                print(report.explanation_json(result))
            elif args.markdown:
                print(report.explanation_markdown(result))
            else:
                print(report.explanation_text(result, style, full=args.full))
            return 0
        window = Window.WEEKLY if args.weekly else Window.SHORT
        sessions = loader.load_recent(Agent(args.agent), window.length, args.at)
        limit_report = explain_limit(sessions, window, args.at)
        if limit_report is None:
            print("No sessions found in that window.", file=sys.stderr)
            return 1
        if args.json:
            print(report.limit_json(limit_report))
        else:
            print(report.limit_text(limit_report, style))
        return 0
    except loader.SessionNotFoundError as error:
        print(f"tokwhy: no session matches {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

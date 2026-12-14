# Contributing to tokwhy

Thanks for helping. Bug reports, log-format fixes and new "why" detectors are all welcome.

## Set up

You need [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/nihalneeru/tokwhy
cd tokwhy
uv sync
uv run tokwhy --help
```

## Before you open a pull request

```sh
uv run ruff format .
uv run ruff check .
uv run mypy          # strict mode; please keep it clean
uv run pytest
```

CI runs the same checks on Linux, macOS and Windows.

## How the code is laid out

| Path | What it does |
| --- | --- |
| `src/tokwhy/sources/` | Parsers that turn Codex and Claude Code logs into one model (`models.py`) |
| `src/tokwhy/analysis/explain.py` | The detectors behind `explain`. Each returns a `Finding` with a weighted cost |
| `src/tokwhy/analysis/limit.py` | Usage-limit window attribution for `limit` |
| `src/tokwhy/report.py` | Terminal, Markdown and JSON output |
| `src/tokwhy/redact.py` | `--redact` |
| `tests/builders.py` | Helpers that write small synthetic logs for tests |
| `tools/codex-sim/` | Runs the real Codex CLI against a fake model to make real-format fixtures |

To add a detector, write a function in `explain.py` that takes a `Session` and returns a
`Finding` or `None`, add its headline and phrase to `HEADLINES` and `PHRASES`, register it
in `explain()`, and add a test.

## When a new agent version breaks parsing

1. Reproduce it with `tools/codex-sim` (set `CODEX_VERSION`) or a synthetic log from
   `tests/builders.py`.
2. Fix the parser so it still reads the older format too.
3. Add a fixture or test that covers the new shape.

## Sharing logs safely

Session logs contain your prompts, file contents and command output. **Never attach a raw
log to an issue.** Instead:

- paste `tokwhy explain --md --redact` or `tokwhy explain --json --redact`, or
- cut the log down to the few lines that break, and replace anything private.

Fixtures committed to this repo must be synthetic or produced by `tools/codex-sim`.

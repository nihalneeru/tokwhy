# tokwhy

**Why did that agent session burn so many tokens? Why did my 5-hour limit run out?**

`tokwhy` reads the session logs that Codex CLI and Claude Code already keep on your
machine and names the causes: large tool results carried through every later request,
files re-read when they had not changed, cache misses after idle gaps, long context,
subagents, and reasoning output. It explains; it does not just count.

Counters like ccusage and CodexBar tell you *how much*. Claude Code's own `/usage`
explains Claude sessions well. Codex shows totals only. `tokwhy` focuses on the gap:
**Codex sessions and Codex usage-limit windows**, with Claude Code support for comparison.

Everything runs locally. Nothing is uploaded.

## Install

```sh
uv tool install git+https://github.com/nihalneeru/tokwhy  # until it is on PyPI
```

Python 3.10+. The only dependency is `zstandard` (on Python below 3.14), for the compressed
`.jsonl.zst` files Codex keeps older sessions in.

## Use

```sh
tokwhy list                 # recent Codex and Claude Code sessions
tokwhy explain              # explain the latest session
tokwhy explain 019b2c4e     # by id prefix, or a path to a .jsonl file
tokwhy explain --full       # every detail line
tokwhy explain --md         # a Markdown report to paste into an issue or PR
tokwhy explain --json       # machine-readable
tokwhy limit                # which sessions used your current Codex 5-hour window
tokwhy limit --weekly       # the weekly window instead
tokwhy limit --at 2026-12-10T15:00
```

![tokwhy explain output](docs/explain.svg)

<sub>A made-up session. Plain-text version: [docs/sample-explain.txt](docs/sample-explain.txt).</sub>

Share a report with `tokwhy explain --md`, which prints Markdown that pastes cleanly into
a GitHub issue, a PR, or Slack ([example](docs/sample-report.md)).

## How it works

| Source | Where | What tokwhy reads |
| --- | --- | --- |
| Codex CLI | `$CODEX_HOME/sessions/**/rollout-*.jsonl` (default `~/.codex`) | `token_count` events (per-request usage and `rate_limits`), tool calls and outputs, compactions, subagent `thread_spawn` links |
| Claude Code | `$CLAUDE_CONFIG_DIR/projects/*/*.jsonl` (default `~/.claude`) | per-response `usage` with cache reads/writes, tool calls and results, sidechain and `subagents/` transcripts |

Causes are ranked by **weighted tokens**: each token kind is scaled by its rough list-price
ratio (cached input ≈ 0.1× fresh input, output ≈ 5–8×) so different kinds can be compared.
These are estimates for ranking, not a bill, and causes overlap.

For `limit`, Codex logs the limit's `used_percent` after every request. Each new high-water
mark is charged to the session (and its subagents) whose request produced it. Whatever was
already used at the first logged reading (the web app, another machine, deleted logs) is
shown on its own line, so the rows add up to the window's total. Claude Code logs no limit readings, so
for Claude the window is estimated from weighted tokens.

## Develop

```sh
uv sync
uv run pytest
uv run mypy          # strict
uv run ruff check . && uv run ruff format --check .
```

No Codex logs of your own? [tools/codex-sim](tools/codex-sim) runs the real Codex CLI
against a scripted fake model and leaves genuine rollout files behind, no OpenAI account
needed. The Codex test fixtures come from it.

See [docs/plan.md](docs/plan.md) for the roadmap.

## License

MIT

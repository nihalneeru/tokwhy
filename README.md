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

Python 3.10+, no runtime dependencies.

## Use

```sh
tokwhy list                 # recent Codex and Claude Code sessions
tokwhy explain              # explain the latest session
tokwhy explain 019b2c4e     # by id prefix, or a path to a .jsonl file
tokwhy explain --json       # machine-readable
tokwhy limit                # which sessions used your current Codex 5-hour window
tokwhy limit --weekly       # the weekly window instead
tokwhy limit --at 2026-12-10T15:00
```

Example (`tokwhy explain`, synthetic session):

```text
40 requests · 3.1M input (93% cached) · 36.0k output · peak context 162.0k · 1 compaction

Why
1. 13 large tool results stayed in context and were re-sent with every later request  [~38% of cost]
   - exec_command npm test: up to ~15.0k tokens, run 6x, re-sent as ~1.2M input over later requests
   - exec_command cat src/checkout/cart.ts: up to ~9.0k tokens, run 7x, re-sent as ~936.0k input
   fix: Ask for narrower output (line ranges, `head`, `rg -l`, quiet test flags), or compact after big dumps.
4. 6 re-reads of 1 file that had not changed  [~13% of cost]
6. 1 cache miss re-processed ~112.5k prompt tokens at full price  [~11% of cost]
   - idle for over 10 min, cache expired: 1 request, ~112.5k tokens
```

Full output: [docs/sample-explain.txt](docs/sample-explain.txt).

## How it works

| Source | Where | What tokwhy reads |
| --- | --- | --- |
| Codex CLI | `$CODEX_HOME/sessions/**/rollout-*.jsonl` (default `~/.codex`) | `token_count` events (per-request usage and `rate_limits`), tool calls and outputs, compactions, subagent `thread_spawn` links |
| Claude Code | `$CLAUDE_CONFIG_DIR/projects/*/*.jsonl` (default `~/.claude`) | per-response `usage` with cache reads/writes, tool calls and results, sidechain and `subagents/` transcripts |

Causes are ranked by **weighted tokens**: each token kind is scaled by its rough list-price
ratio (cached input ≈ 0.1× fresh input, output ≈ 5–8×) so different kinds can be compared.
These are estimates for ranking, not a bill, and causes overlap.

For `limit`, Codex logs the limit's `used_percent` after every request. Each new high-water
mark is charged to the session (and its subagents) whose request produced it, so the
per-session shares add up to the window's total. Claude Code logs no limit readings, so
for Claude the window is estimated from weighted tokens.

## Develop

```sh
uv sync
uv run pytest
uv run mypy          # strict
uv run ruff check . && uv run ruff format --check .
```

See [docs/plan.md](docs/plan.md) for the roadmap.

## License

MIT

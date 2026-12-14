# tokwhy

[![CI](https://github.com/nihalneeru/tokwhy/actions/workflows/ci.yml/badge.svg)](https://github.com/nihalneeru/tokwhy/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tokwhy)](https://pypi.org/project/tokwhy/)
[![Python](https://img.shields.io/pypi/pyversions/tokwhy)](https://pypi.org/project/tokwhy/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Why did that agent session burn so many tokens? Why did my 5-hour limit run out?**

`tokwhy` reads the session logs that Codex CLI and Claude Code already keep on your
machine and names the causes: a long conversation re-sent with every request, big tool
outputs riding along in context, files re-read when they had not changed, cache misses
after breaks, a heavy fixed prompt, subagents, and reasoning output. It explains; it does
not just count.

Counters like ccusage and CodexBar tell you *how much*. Claude Code's own `/usage`
explains Claude sessions well. Codex shows totals only. `tokwhy` focuses on the gap:
**Codex sessions and Codex usage-limit windows**, with Claude Code support alongside.

**Everything runs locally. Nothing is uploaded.**

![tokwhy explain output](https://raw.githubusercontent.com/nihalneeru/tokwhy/main/docs/explain.svg)

<sub>A made-up session. Plain-text version: [docs/sample-explain.txt](docs/sample-explain.txt).</sub>

## Install

```sh
uv tool install tokwhy      # or: pipx install tokwhy
```

Python 3.10+, macOS, Linux and Windows. The only dependency is `zstandard` (on Python
below 3.14), for the compressed `.jsonl.zst` files Codex keeps older sessions in.

## Use

```sh
tokwhy list                 # recent Codex and Claude Code sessions
tokwhy explain              # explain the latest session
tokwhy explain 7248df       # by id (any part of it), or a path to a log file
tokwhy explain --full       # every detail line
tokwhy limit                # which sessions used your current Codex 5-hour window
tokwhy limit --weekly       # the weekly window instead
tokwhy limit --at 2026-12-10T15:00
```

### Sharing a report

```sh
tokwhy explain --md --redact
```

`--md` prints Markdown that pastes cleanly into a GitHub issue, a PR, or Slack
([example](docs/sample-report.md)). `--redact` removes your prompt, folder, file names and
commands first: files become `file-1.py`, `file-2.ts`, and commands keep only the program
name and flags. `--json` gives machine-readable output and also accepts `--redact`.

## How it works

| Source | Where | What tokwhy reads |
| --- | --- | --- |
| Codex CLI | `$CODEX_HOME/sessions/**/rollout-*.jsonl[.zst]` (default `~/.codex`) | `token_count` events (per-request usage and `rate_limits`), tool calls and outputs, compactions, subagent `thread_spawn` links |
| Claude Code | `$CLAUDE_CONFIG_DIR/projects/*/*.jsonl` (default `~/.claude`) | per-response `usage` with cache reads and writes (and their 5-minute or 1-hour lifetime), tool calls and results, subagent transcripts |

Causes are ranked by **weighted tokens**: each token kind is scaled by its rough list-price
ratio (cached input ≈ 0.1× fresh input, output ≈ 5–8×) so different kinds can be compared.

For `limit`, Codex logs the limit's `used_percent` after every request. Each new high-water
mark is charged to the session (and its subagents) whose request produced it. Whatever was
already used at the first logged reading (the web app, another machine, deleted logs) is
shown on its own line, so the rows add up to the window's total.

## Limitations

- **Shares are estimates.** Weights are list-price ratios, not your plan's real billing,
  and causes overlap (a re-read file is also a big tool output), so shares do not add up
  to 100%.
- **Tool output sizes are approximate:** about 4 characters per token.
- **Claude Code logs no usage-limit readings,** so `limit --agent claude` estimates the
  window from tokens instead of measuring it.
- **Agent log formats change often.** tokwhy is tested against Codex CLI 0.177 and current
  Claude Code. If a newer version breaks it, please
  [open an issue](https://github.com/nihalneeru/tokwhy/issues/new/choose).

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup and how to share a log safely.

## License

MIT

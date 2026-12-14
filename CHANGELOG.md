# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-14

First public release.

### Added

- `tokwhy explain` names what used up one Codex or Claude Code session's tokens: long
  conversation history, big tool outputs kept in context, unchanged re-reads, cache misses
  (idle gaps, resumed sessions, compaction, model switches), the fixed prompt, subagents,
  and output and reasoning.
- `tokwhy limit` shows which sessions used a Codex 5-hour or weekly limit window.
- `tokwhy list` shows recent sessions from both agents.
- Output as a colour terminal report, Markdown (`--md`) or JSON (`--json`), and
  `--redact` to remove prompts, folders, file names and commands before sharing.
- Reads Codex's compressed `.jsonl.zst` rollouts.
- `tools/codex-sim` produces genuine Codex rollouts without an OpenAI account.

[0.1.0]: https://github.com/nihalneeru/tokwhy/releases/tag/v0.1.0

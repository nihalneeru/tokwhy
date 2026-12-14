# tokwhy plan

## Goal

A local CLI that explains why a **Codex** session used its tokens and why a Codex
**5-hour limit window** ran out. Claude Code logs are supported, but tokwhy does not try
to match Claude Code's own `/usage` or CodeBurn there. Clean, strictly typed Python,
public GitHub repo, real users.

## What is built (scaffold, 2026-12-14)

- Parsers for Codex rollouts and Claude Code transcripts into one model
  (`Session`, `ModelCall`, `ToolCall`, `RateLimitSample`), including subagents.
- `tokwhy explain`: six causes, ranked by weighted tokens:
  large tool results carried in context, unchanged re-reads, cache misses (idle gap,
  compaction, model switch, prefix change), long context, subagents, output/reasoning.
- `tokwhy limit`: charges each rise in Codex `used_percent` to the session that caused it.
- `tokwhy list`, `--json` output, 19 tests on synthetic logs, mypy strict, ruff, CI.

**Not yet checked against real logs.** The parsers follow the documented formats, but
the first job is to run them on real `~/.codex` and `~/.claude` folders.

## Milestones (winter break)

1. **Real logs (week 1).** Run on your own Codex and Claude Code sessions. Fix parser
   gaps, add anonymised real-world fixtures, tune thresholds (2k-token "large" result,
   64k "long" context, cache TTLs). Check the limit attribution against Codex `/status`.
2. **Better "why" (week 2).** Per-turn timeline (`explain --turns`) showing which user
   prompt started the expensive stretch. Name MCP tools and the biggest instruction
   files (AGENTS.md) in the fixed prompt. Model-aware weights (`--weights` file).
3. **Release (week 3).** Package on PyPI, `uv tool install tokwhy`, README with a real
   (anonymised) example, short demo GIF, post to r/codex and the Codex GitHub discussions.
4. **Stretch.** `tokwhy diff A B` to compare two sessions on the same task;
   `tokwhy repos` cost-per-repo report (tests the freelancer per-client idea);
   Markdown/HTML shareable report.

## Open questions

- Codex log format moves fast (subagents, compaction). Keep parsers tolerant and pin
  fixtures by `cli_version`.
- Weighted tokens are list-price ratios. Codex's limit may weight models differently;
  the `limit` command uses measured `used_percent`, so it does not depend on weights.

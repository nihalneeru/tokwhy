"""Write small, realistic Codex and Claude Code logs for tests."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

START = datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc)


def _iso(stamp: datetime) -> str:
    return stamp.isoformat().replace("+00:00", "Z")


class CodexLog:
    """Builds a Codex rollout file one event at a time."""

    def __init__(self, session_id: str, *, source: Any = "cli", start: datetime = START) -> None:
        self.session_id = session_id
        self.now = start
        self.lines: list[dict[str, Any]] = []
        self.total = {"input": 0, "cached": 0, "output": 0, "reasoning": 0}
        self._add(
            "session_meta",
            {
                "id": session_id,
                "timestamp": _iso(start),
                "cwd": "/home/dev/app",
                "originator": "codex_cli_rs",
                "cli_version": "0.80.0",
                "source": source,
            },
        )
        self._add("turn_context", {"cwd": "/home/dev/app", "model": "gpt-5-codex"})

    def _add(self, kind: str, payload: dict[str, Any]) -> None:
        self.lines.append({"timestamp": _iso(self.now), "type": kind, "payload": payload})

    def wait(self, minutes: float) -> CodexLog:
        self.now += timedelta(minutes=minutes)
        return self

    def user(self, text: str) -> CodexLog:
        self._add(
            "response_item",
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]},
        )
        return self

    def shell(self, call_id: str, command: list[str], output: str) -> CodexLog:
        args = json.dumps({"cmd": command, "workdir": "/home/dev/app"})
        self._add(
            "response_item",
            {
                "type": "function_call",
                "name": "exec_command",
                "arguments": args,
                "call_id": call_id,
            },
        )
        wrapped = json.dumps({"output": output, "metadata": {"exit_code": 0}})
        self._add(
            "response_item", {"type": "function_call_output", "call_id": call_id, "output": wrapped}
        )
        return self

    def patch(self, call_id: str, path: str) -> CodexLog:
        body = f"*** Begin Patch\n*** Update File: {path}\n@@\n-a\n+b\n*** End Patch"
        self._add(
            "response_item",
            {"type": "custom_tool_call", "name": "apply_patch", "input": body, "call_id": call_id},
        )
        self._add(
            "response_item",
            {"type": "custom_tool_call_output", "call_id": call_id, "output": "Success"},
        )
        return self

    def request(
        self,
        input_tokens: int,
        cached: int,
        output: int = 100,
        reasoning: int = 0,
        limit_percent: float | None = None,
        resets_at: datetime | None = None,
        repeat: bool = False,
    ) -> CodexLog:
        last = {
            "input_tokens": input_tokens,
            "cached_input_tokens": cached,
            "output_tokens": output,
            "reasoning_output_tokens": reasoning,
            "total_tokens": input_tokens + output,
        }
        self.total["input"] += input_tokens
        self.total["cached"] += cached
        self.total["output"] += output
        self.total["reasoning"] += reasoning
        total = {
            "input_tokens": self.total["input"],
            "cached_input_tokens": self.total["cached"],
            "output_tokens": self.total["output"],
            "reasoning_output_tokens": self.total["reasoning"],
            "total_tokens": self.total["input"] + self.total["output"],
        }
        limits: dict[str, Any] | None = None
        if limit_percent is not None:
            reset = resets_at or START + timedelta(hours=5)
            limits = {
                "primary": {
                    "used_percent": limit_percent,
                    "window_minutes": 300,
                    "resets_at": int(reset.timestamp()),
                },
                "secondary": {
                    "used_percent": limit_percent / 10,
                    "window_minutes": 10080,
                    "resets_at": int((reset + timedelta(days=3)).timestamp()),
                },
            }
        payload = {
            "type": "token_count",
            "info": {
                "total_token_usage": total,
                "last_token_usage": last,
                "model_context_window": 272000,
            },
            "rate_limits": limits,
        }
        self._add("event_msg", payload)
        if repeat:
            self._add("event_msg", payload)
        return self

    def compact(self) -> CodexLog:
        self._add("compacted", {"message": "", "replacement_history": []})
        self._add("event_msg", {"type": "context_compacted"})
        return self

    def write(self, home: Path, name: str | None = None) -> Path:
        folder = home / "sessions" / "2026" / "12" / "10"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (name or f"rollout-2026-12-10T14-00-00-{self.session_id}.jsonl")
        path.write_text("\n".join(json.dumps(line) for line in self.lines) + "\n")
        return path


class ClaudeLog:
    """Builds a Claude Code transcript."""

    def __init__(self, session_id: str, *, start: datetime = START) -> None:
        self.session_id = session_id
        self.now = start
        self.lines: list[dict[str, Any]] = []
        self._n = 0

    def _base(self, kind: str, sidechain: bool) -> dict[str, Any]:
        self._n += 1
        return {
            "type": kind,
            "uuid": f"u{self._n}",
            "sessionId": self.session_id,
            "timestamp": _iso(self.now),
            "cwd": "/home/dev/web",
            "isSidechain": sidechain,
        }

    def wait(self, minutes: float) -> ClaudeLog:
        self.now += timedelta(minutes=minutes)
        return self

    def user(self, text: str) -> ClaudeLog:
        line = self._base("user", False)
        line["message"] = {"role": "user", "content": text}
        self.lines.append(line)
        return self

    def assistant(
        self,
        msg_id: str,
        *,
        fresh: int,
        read: int,
        write: int,
        output: int = 200,
        tool: tuple[str, str, dict[str, Any]] | None = None,
        sidechain: bool = False,
        hour_cache: bool = False,
    ) -> ClaudeLog:
        usage: dict[str, Any] = {
            "input_tokens": fresh,
            "cache_read_input_tokens": read,
            "cache_creation_input_tokens": write,
            "output_tokens": output,
        }
        if hour_cache:
            usage["cache_creation"] = {
                "ephemeral_5m_input_tokens": 0,
                "ephemeral_1h_input_tokens": write,
            }
        blocks: list[dict[str, Any]] = [{"type": "text", "text": "ok"}]
        if tool:
            blocks.append({"type": "tool_use", "id": tool[0], "name": tool[1], "input": tool[2]})
        # Claude Code writes one line per content block, repeating the usage.
        for block in blocks:
            line = self._base("assistant", sidechain)
            line["requestId"] = f"req_{msg_id}"
            line["message"] = {
                "id": msg_id,
                "role": "assistant",
                "model": "claude-sonnet-5-5",
                "content": [block],
                "usage": usage,
            }
            self.lines.append(line)
        return self

    def result(self, tool_id: str, text: str, sidechain: bool = False) -> ClaudeLog:
        line = self._base("user", sidechain)
        line["message"] = {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": text}],
        }
        self.lines.append(line)
        return self

    def write(self, home: Path, project: str = "-home-dev-web") -> Path:
        folder = home / "projects" / project
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.session_id}.jsonl"
        path.write_text("\n".join(json.dumps(line) for line in self.lines) + "\n")
        return path

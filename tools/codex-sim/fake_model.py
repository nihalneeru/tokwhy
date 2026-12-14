"""A scripted stand-in for the OpenAI Responses API, for driving the real Codex CLI.

Each request gets the next step of a scenario file (a shell command, a patch or a final
message), a usage block sized from the request body, and Codex rate-limit headers that
climb a little every request. Codex writes all of it into a genuine rollout file.

    python fake_model.py PORT SCENARIO.json [--start-percent 6]
"""

from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

COMPACTION_MARKER = b"CONTEXT CHECKPOINT COMPACTION"


class State:
    def __init__(self, steps: list[dict[str, Any]], start_percent: float) -> None:
        self.steps = steps
        self.step = 0
        self.previous_input = 0
        self.percent = start_percent
        self.resets_at = int(time.time()) + 4 * 3600


def _sse(events: list[dict[str, Any]]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def _item(step: dict[str, Any], call_id: str) -> dict[str, Any]:
    if step["kind"] == "shell":
        return {
            "type": "function_call",
            "call_id": call_id,
            "name": "exec_command",
            "arguments": json.dumps({"cmd": step["cmd"]}),
        }
    if step["kind"] == "patch":
        return {
            "type": "custom_tool_call",
            "call_id": call_id,
            "name": "apply_patch",
            "input": step["patch"],
        }
    return {
        "type": "message",
        "role": "assistant",
        "id": f"msg_{call_id}",
        "content": [{"type": "output_text", "text": step.get("text", "Done.")}],
    }


def make_handler(state: State) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            body = b'{"data": [], "models": []}'
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("content-length", 0)))
            if not self.path.endswith("/responses"):
                self.send_response(404)
                self.end_headers()
                return
            if COMPACTION_MARKER in raw:
                step: dict[str, Any] = {
                    "kind": "msg",
                    "text": "Summary of the work so far.",
                    "out": 800,
                }
            else:
                step = state.steps[min(state.step, len(state.steps) - 1)]
                state.step += 1

            input_tokens = len(raw) // 4
            cached = 0 if step.get("miss") else min(state.previous_input, input_tokens)
            cached -= cached % 128  # caches work in 128-token blocks
            state.previous_input = input_tokens
            state.percent += step.get("pct", 0.6)

            response_id = f"resp_{time.time_ns()}"
            output, reasoning = step.get("out", 300), step.get("reasoning", 200)
            events = [
                {"type": "response.created", "response": {"id": response_id}},
                {
                    "type": "response.output_item.done",
                    "item": _item(step, f"call_{time.time_ns()}"),
                },
                {
                    "type": "response.completed",
                    "response": {
                        "id": response_id,
                        "usage": {
                            "input_tokens": input_tokens,
                            "input_tokens_details": {"cached_tokens": cached},
                            "output_tokens": output,
                            "output_tokens_details": {"reasoning_tokens": reasoning},
                            "total_tokens": input_tokens + output,
                        },
                    },
                },
            ]
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            for which, percent, minutes, reset in (
                ("primary", state.percent, 300, state.resets_at),
                ("secondary", state.percent / 6, 10080, state.resets_at + 3 * 86400),
            ):
                self.send_header(f"x-codex-{which}-used-percent", f"{percent:.1f}")
                self.send_header(f"x-codex-{which}-window-minutes", str(minutes))
                self.send_header(f"x-codex-{which}-reset-at", str(reset))
            self.end_headers()
            self.wfile.write(_sse(events))

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("port", type=int)
    parser.add_argument("scenario")
    parser.add_argument("--start-percent", type=float, default=6.0)
    args = parser.parse_args()
    with open(args.scenario, encoding="utf-8") as handle:
        state = State(json.load(handle), args.start_percent)
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(state)).serve_forever()


if __name__ == "__main__":
    main()

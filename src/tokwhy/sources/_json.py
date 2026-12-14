"""Small helpers for reading loosely-typed JSON log lines without ``Any`` leaking."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any

JSONObject = dict[str, Any]


class ZstdUnavailableError(RuntimeError):
    """Raised for a ``.jsonl.zst`` file when no zstd decoder is installed."""


def _open_zstd(path: Path) -> IO[str]:
    try:  # Python 3.14+ ships zstd in the standard library.
        from compression import zstd  # type: ignore[import-not-found,unused-ignore]

        handle: IO[str] = zstd.open(path, "rt", encoding="utf-8", errors="replace")
        return handle
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError as error:
        raise ZstdUnavailableError(
            f"{path.name} is zstd-compressed; install tokwhy with its dependencies "
            "(the `zstandard` package) to read it"
        ) from error
    reader = zstandard.ZstdDecompressor().stream_reader(path.open("rb"), closefd=True)
    return io.TextIOWrapper(reader, encoding="utf-8", errors="replace")


def open_text(path: Path) -> IO[str]:
    """Open a plain or ``.zst``-compressed log file as text."""
    if path.suffix == ".zst":
        return _open_zstd(path)
    return path.open(encoding="utf-8", errors="replace")


def iter_jsonl(path: Path) -> Iterator[JSONObject]:
    """Yield each JSON object in a ``.jsonl`` (or ``.jsonl.zst``) file, skipping broken lines."""
    with open_text(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def obj(value: object, key: str) -> JSONObject:
    """Return ``value[key]`` if it is a JSON object, else an empty dict."""
    if isinstance(value, dict):
        child = value.get(key)
        if isinstance(child, dict):
            return child
    return {}


def string(value: JSONObject, key: str) -> str | None:
    child = value.get(key)
    return child if isinstance(child, str) else None


def integer(value: JSONObject, key: str) -> int:
    child = value.get(key)
    if isinstance(child, bool):
        return 0
    if isinstance(child, (int, float)):
        return int(child)
    return 0


def number(value: JSONObject, key: str) -> float | None:
    child = value.get(key)
    if isinstance(child, bool) or not isinstance(child, (int, float)):
        return None
    return float(child)


def items(value: JSONObject, key: str) -> list[object]:
    child = value.get(key)
    return list(child) if isinstance(child, list) else []


def parse_time(raw: object) -> datetime | None:
    """Parse an ISO-8601 string or a Unix timestamp into an aware UTC datetime."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        seconds = raw / 1000 if raw > 1e12 else raw
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    if isinstance(raw, str) and raw:
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    return None


def text_length(content: object) -> int:
    """Count characters in a tool result, whatever shape the agent stored it in."""
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(text_length(part) for part in content)
    if isinstance(content, dict):
        for key in ("text", "content", "output"):
            if key in content:
                return text_length(content[key])
        if content.get("type") == "image":
            return 6000  # images cost roughly 1.5k tokens
    return 0


def first_text(content: object) -> str | None:
    """Return the first plain-text block from a message ``content`` value."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    return text
    return None

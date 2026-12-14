"""Find which files a shell command printed, so re-reads can be counted."""

from __future__ import annotations

import re
import shlex

_READERS = {"cat", "head", "tail", "nl", "less", "more", "bat", "sed", "awk", "wc", "xxd"}
_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")


def _unwrap(command: str) -> str:
    """Strip a ``bash -lc '...'`` wrapper if present."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    if (
        len(parts) >= 3
        and parts[0].rsplit("/", 1)[-1] in {"bash", "sh", "zsh"}
        and parts[1]
        in {
            "-c",
            "-lc",
        }
    ):
        return parts[2]
    return command


def read_paths(command: str) -> tuple[str, ...]:
    """Return the file paths that ``command`` dumps into the agent's context.

    Only plain readers such as ``cat``, ``sed -n``, ``head`` and ``nl`` count.
    Searches like ``rg`` print matches, not whole files, so they are ignored.
    """
    found: list[str] = []
    for segment in _SPLIT.split(_unwrap(command)):
        try:
            words = shlex.split(segment)
        except ValueError:
            continue
        if not words or words[0].rsplit("/", 1)[-1] not in _READERS:
            continue
        program = words[0].rsplit("/", 1)[-1]
        args = words[1:]
        if program in {"sed", "awk"} and args:
            # The first non-flag argument is the script, not a file.
            rest: list[str] = []
            script_seen = False
            skip_next = False
            for arg in args:
                if skip_next:
                    skip_next = False
                    continue
                if arg in {"-e", "-f"}:
                    script_seen = True
                    skip_next = True
                    continue
                if arg.startswith("-"):
                    continue
                if not script_seen:
                    script_seen = True
                    continue
                rest.append(arg)
            args = rest
        skip_next = False
        for arg in args:
            if skip_next:
                skip_next = False
                continue
            if arg in {">", ">>", "<", "2>"} or (
                arg in {"-n", "-c"} and program in {"head", "tail"}
            ):
                skip_next = True
                continue
            if arg.startswith("-") or arg.startswith(">") or arg.startswith("<"):
                continue
            if arg.isdigit() or "$" in arg or "*" in arg:
                continue  # numbers, shell variables and globs are not file names
            found.append(arg)
    return tuple(found)

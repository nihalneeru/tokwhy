"""Minimal ANSI styling that switches itself off for pipes and ``NO_COLOR``."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

_CODES = {
    "bold": "1",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "cyan": "36",
}


@dataclass(frozen=True, slots=True)
class Style:
    color: bool

    @classmethod
    def auto(cls) -> Style:
        wanted = sys.stdout.isatty() and "NO_COLOR" not in os.environ
        return cls(color=wanted or "FORCE_COLOR" in os.environ)

    def __call__(self, text: str, *styles: str) -> str:
        if not self.color or not styles:
            return text
        codes = ";".join(_CODES[s] for s in styles)
        return f"\033[{codes}m{text}\033[0m"

    def share(self, fraction: float) -> str:
        """A percentage, coloured by how much it matters."""
        text = f"{fraction * 100:3.0f}%"
        if fraction >= 0.25:
            return self(text, "bold", "red")
        if fraction >= 0.10:
            return self(text, "yellow")
        return self(text, "dim")

    def bar(self, fraction: float, width: int = 20) -> str:
        filled = round(max(0.0, min(fraction, 1.0)) * width)
        return self("█" * filled, "cyan") + self("░" * (width - filled), "dim")


PLAIN = Style(color=False)

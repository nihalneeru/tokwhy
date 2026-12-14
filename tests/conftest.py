from __future__ import annotations

from pathlib import Path

import pytest

from tokwhy.loader import Roots


@pytest.fixture
def roots(tmp_path: Path) -> Roots:
    return Roots(codex=tmp_path / "codex", claude=tmp_path / "claude")

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tokwhy.cli import main

from .builders import CodexLog


def test_explain_latest_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "codex"
    CodexLog("only").user("hello").request(70_000, 0).request(80_000, 70_000).write(home)
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))

    assert main(["explain", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["session"]["id"] == "only"
    assert {f["kind"] for f in data["findings"]} >= {"base_prompt", "history", "output"}

    assert main(["limit"]) == 0
    assert main(["list"]) == 0
    assert "only" in capsys.readouterr().out


def test_unknown_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert main(["explain", "nope"]) == 1

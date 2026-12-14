from __future__ import annotations

import pytest

from tokwhy.sources._shell import read_paths


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("cat src/app.py", ("src/app.py",)),
        ("sed -n '1,200p' src/app.py", ("src/app.py",)),
        ("bash -lc 'nl -ba README.md | head -n 50'", ("README.md",)),
        ("head -n 40 a.py && tail -20 b.py", ("a.py", "b.py")),
        ("rg -n TODO src", ()),
        ("cat a.py > out.txt", ("a.py",)),
        ("ls -la", ()),
        ('cat "$F" notes/*.md', ()),
    ],
)
def test_read_paths(command: str, expected: tuple[str, ...]) -> None:
    assert read_paths(command) == expected

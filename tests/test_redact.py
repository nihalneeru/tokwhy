from __future__ import annotations

from tokwhy import report
from tokwhy.analysis import explain
from tokwhy.analysis.explain import Kind
from tokwhy.loader import Roots
from tokwhy.models import Session
from tokwhy.redact import redact
from tokwhy.sources import claude

from .builders import ClaudeLog

SECRET_FILE = "/Users/sam/clients/acme-payroll/src/salaries.py"


def _session(roots: Roots) -> Session:
    read = ("t1", "Read", {"file_path": SECRET_FILE})
    again = ("t2", "Read", {"file_path": SECRET_FILE})
    bash = ("t3", "Bash", {"command": f"cd /Users/sam/clients/acme-payroll && cat {SECRET_FILE}"})
    log = (
        ClaudeLog("r")
        .user("Give the acme payroll team a raise in salaries.py")
        .assistant("m1", fresh=5, read=0, write=20_000, tool=read)
        .result("t1", "x" * 20_000)
        .assistant("m2", fresh=5, read=20_000, write=5_000, tool=again)
        .result("t2", "x" * 20_000)
        .assistant("m3", fresh=5, read=25_000, write=5_000, tool=bash)
        .result("t3", "x" * 20_000)
        .assistant("m4", fresh=5, read=30_000, write=5_000)
    )
    return claude.parse(log.write(roots.claude))


def test_redacted_report_leaks_nothing(roots: Roots) -> None:
    session = _session(roots)
    result = explain(redact(session))
    for text in (
        report.explanation_text(result, full=True),
        report.explanation_markdown(result),
        report.explanation_json(result),
    ):
        for secret in ("acme", "payroll", "salaries", "/Users/sam", "raise"):
            assert secret not in text, (secret, text)
        assert "<project>" in text


def test_redaction_keeps_rereads_grouped(roots: Roots) -> None:
    result = explain(redact(_session(roots)))
    (rereads,) = [f for f in result.findings if f.kind is Kind.REREADS]
    assert rereads.details[0].startswith("file-1.py: read 3x")
    carried = next(f for f in result.findings if f.kind is Kind.CARRIED)
    assert any("cd … && cat file-1.py" in d for d in carried.details)

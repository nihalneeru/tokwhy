"""Create the made-up `invoicer` project that the scenarios work in."""

from __future__ import annotations

import random
import sys
from pathlib import Path

root = Path(sys.argv[1])
(root / "src" / "invoicer").mkdir(parents=True, exist_ok=True)
(root / "tests").mkdir(exist_ok=True)
random.seed(7)
lines = [
    '"""Invoice totals: line items, discounts, tax and currency rounding."""',
    "from decimal import Decimal, ROUND_HALF_EVEN",
    "",
]
for i in range(260):
    lines += [
        f"def rule_{i:03d}(amount: Decimal, rate: Decimal) -> Decimal:",
        f'    """Pricing rule {i}: apply tier {i % 7} adjustment and round to cents."""',
        f"    adjusted = amount * (Decimal(1) + rate * Decimal('{random.random():.4f}'))",
        "    return adjusted.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)",
        "",
    ]
(root / "src" / "invoicer" / "totals.py").write_text("\n".join(lines) + "\n")
tests = ["from invoicer.totals import *", ""]
for i in range(60):
    tests += [
        f"def test_rule_{i:03d}():",
        f"    assert rule_{i:03d}(Decimal('10.00'), Decimal('0.2')) > 0",
        "",
    ]
(root / "tests" / "test_totals.py").write_text("\n".join(tests))
script = root / "run_tests.sh"
script.write_text(
    '#!/bin/sh\nfor i in $(seq 1 120); do echo "tests/test_totals.py::test_rule_$i FAILED - '
    "AssertionError: expected 12.35 got 12.34 (rounding mode HALF_UP vs HALF_EVEN) in "
    "src/invoicer/totals.py\"; done\necho '120 failed in 3.21s'\n"
)
script.chmod(0o755)

"""The documents must describe tests that exist."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_named_tests_exist():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
    page = (ROOT / "docs" / "TEST-CASES.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`(test_\w+)`", page))
    assert len(named) > 40
    assert not [n for n in named if f"def {n}(" not in code]
    for need in [f"FR{i}" for i in range(1, 12)]:
        assert f"| {need} |" in page

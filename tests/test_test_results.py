"""The Test Results Report's source agrees with the test case specification (docs/test-cases/build_results.py)."""
import sys
from collections import defaultdict

from contract import ROOT

sys.path.insert(0, str(ROOT / "docs" / "test-cases"))
import build_results  # noqa: E402


def test_every_case_has_a_consistent_result():
    spec, res, auto = build_results.load()
    by_case = defaultdict(list)
    for t in auto["tests"]:
        for c in t["cases"]:
            by_case[c].append(t)
    build_results.check(spec, res, by_case)  # raises SystemExit naming each problem


def test_the_evaluation_tables_are_rectangular():
    _, res, _ = build_results.load()
    for table in res["evaluation"]["tables"]:
        assert all(len(row) == len(table["columns"]) == len(table["widths"]) for row in table["rows"]), table["title"]

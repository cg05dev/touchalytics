"""Collect automated test results for the Test Results Report.

Reads the JUnit XML that pytest and Gradle write, links each test to the test cases (TC-...) it
verifies, and writes docs/test-cases/results/automated.json, which build_results.py reads. The
JSON keeps test names, outcomes and timings only (no host names or local paths), so it can be
committed as the evidence for the automated cases.

A test verifies the cases named:
  * in its own name, docstring, comments or body;
  * otherwise, in the nearest section comment above it (``# ---- TC-API-01``);
  * otherwise, in its module or class documentation;
  * plus the explicit links in FILE_CASES, for tests that name no case.

    server/.venv/bin/python -m pytest --junitxml=data/test-results/pytest.xml
    (cd android && ./gradlew :app:testDebugUnitTest)
    server/.venv/bin/python docs/test-cases/collect_results.py --commit $(git rev-parse --short HEAD)
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "results" / "automated.json"
CASE = re.compile(r"TC-[A-Z]+-\d{2}")
JAVA_TESTS = ROOT / "android" / "app" / "src" / "test" / "java"

# Tests that name no case (written before case IDs, or for decisions D13-D16), linked by exact test
# name to the case whose Expected Output they check. Tests not listed here and naming no case are
# supporting tests (documentation checks, the feature reference) and are reported as such.
FILE_CASES = {
    "tests/test_schema.py": {
        "test_all_tables_exist": ["TC-DB-01"], "test_use_cases_are_seeded": ["TC-DB-01"],
        "test_strokes_feature_columns_in_database_follow_feature_order": ["TC-DB-01", "TC-FX-02"],
        "test_phase2_stroke_and_points_insert": ["TC-DB-02"], "test_phase2_stroke_missing_any_feature_is_rejected": ["TC-DB-02"],
        "test_phase2_stroke_needs_client_id": ["TC-DB-02"], "test_legacy_row_with_11_values_and_19_nulls_is_accepted": ["TC-DB-02"],
        "test_legacy_row_missing_a_phase1_value_is_rejected": ["TC-DB-02"],
        "test_legacy_row_with_zero_filled_new_feature_is_rejected": ["TC-DB-02"],
        "test_stroke_for_unknown_user_is_rejected": ["TC-DB-03"], "test_touch_point_for_unknown_stroke_is_rejected": ["TC-DB-03"],
        "test_stroke_for_unknown_use_case_is_rejected": ["TC-DB-03"], "test_auth_event_references_user_and_model": ["TC-DB-03"],
        "test_deleting_a_user_removes_their_strokes_and_points": ["TC-DB-03"],
        "test_failed_point_rolls_back_the_whole_stroke": ["TC-DB-04"],
        "test_login_count_query_uses_the_user_index": ["TC-DB-05"],
        "test_duplicate_client_stroke_id_is_rejected": ["TC-API-02"],
        "test_only_one_model_version_can_be_current": ["TC-ML-04"],
    },
    "tests/test_contract.py": {"*": ["TC-FX-02", "TC-API-10"]},
    "tests/server/test_balanced_enrollment.py": {
        "test_only_the_capped_strokes_count": ["TC-API-05"], "test_one_use_case_never_enrolls": ["TC-API-05"],
        "test_25_and_25_enrolls_and_authenticates": ["TC-API-05", "TC-API-07"],
        "test_the_cap_is_the_threshold_shared_out": ["TC-INT-02"], "test_the_cap_follows_the_registered_use_cases": ["TC-API-05"],
        "test_the_trainer_uses_the_same_rule_and_trains_on_every_stroke": ["TC-ML-01"],
    },
    "tests/server/test_training_exclusions.py": {"*": ["TC-CA-05"], "test_the_trainer_skips_excluded_strokes": ["TC-ML-01"]},
    "tests/server/test_evaluate.py": {"*": ["TC-CA-06"], "test_stranger_eer_separates_distinct_styles": ["TC-ML-04"],
                                      "test_the_tuned_forest_rejects_strangers_the_knn_cannot": ["TC-ML-04"]},
    "UseCaseRegistryTest.java": {"*": ["TC-UC-01"]},
    "UseCaseProgressTest.java": {"*": ["TC-UC-02", "TC-SC-09"]},
    "ServerCountTest.java": {"*": ["TC-SC-02"]},
    "StrokeProcessorTest.java": {
        "theSamePointsGiveTheSameUploadInEveryUseCase": ["TC-FX-05"],
        "theUploadAndTheAuthenticationUseTheSameFeatures": ["TC-FX-05"]},
}


def _linked(rel: str, func: str) -> list[str]:
    """Cases FILE_CASES gives a test. Files are matched by name, so a moved package still matches."""
    for path, names in FILE_CASES.items():
        if Path(rel).name == Path(path).name:
            return names.get(func, []) + names.get("*", [])
    return []


def _cases(text: str) -> list[str]:
    return sorted(set(CASE.findall(text)))


def _python_map(path: Path) -> dict[str, list[str]]:
    """test function name -> case IDs, for one pytest file."""
    lines = path.read_text().splitlines()
    module_doc = re.match(r'\s*(?:"""|\'\'\')(.*?)(?:"""|\'\'\')', path.read_text(), re.S)
    module_cases = _cases(module_doc.group(1)) if module_doc else []
    out, section = {}, []
    starts = [i for i, l in enumerate(lines) if re.match(r"\s*(async\s+)?def test_\w+|class \w+", l)]
    for i, line in enumerate(lines):
        if re.match(r"#\s*-{3,}.*TC-", line):
            section = _cases(line)
        m = re.match(r"(\s*)(?:async\s+)?def (test_\w+)", line)
        if not m:
            continue
        end = next((j for j in starts if j > i), len(lines))
        # decorators and comments directly above belong to the test
        top = i
        while top > 0 and re.match(r"\s*(@|#(?!\s*-{3,}))", lines[top - 1]):
            top -= 1
        own = _cases("\n".join(lines[top:end]))
        out[m.group(2)] = own or section or module_cases
    return out


def _java_map(path: Path) -> dict[str, list[str]]:
    """test method name -> case IDs, for one JUnit file."""
    text = path.read_text()
    lines = text.splitlines()
    first_test = next((i for i, l in enumerate(lines) if "@Test" in l), len(lines))
    class_cases = _cases("\n".join(lines[:first_test]))
    out = {}
    tests = [i for i, l in enumerate(lines) if "@Test" in l]
    for n, i in enumerate(tests):
        end = tests[n + 1] if n + 1 < len(tests) else len(lines)
        top = i
        while top > 0 and re.match(r"\s*(\*|/\*\*|//|@)", lines[top - 1]):
            top -= 1
        block = "\n".join(lines[top:end])
        m = re.search(r"void\s+(\w+)\s*\(", block)
        if m:
            out[m.group(1)] = _cases(block) or class_cases
    return out


def _outcome(tc: ET.Element) -> str:
    for tag, name in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
        if tc.find(tag) is not None:
            return name
    return "passed"


def _pytest(xml_path: Path) -> list[dict]:
    tests, maps = [], {}
    for tc in ET.parse(xml_path).getroot().iter("testcase"):
        parts = tc.get("classname", "").split(".")
        # classname is the module path, plus the class for class-based tests
        rel = None
        for k in range(len(parts), 0, -1):
            candidate = Path(*parts[:k]).with_suffix(".py")
            if (ROOT / candidate).exists():
                rel = candidate.as_posix()
                break
        name = tc.get("name", "")
        func = name.split("[")[0]
        cases = []
        if rel:
            maps.setdefault(rel, _python_map(ROOT / rel))
            cases = list(maps[rel].get(func, [])) + _linked(rel, func)
        tests.append({"suite": "pytest", "file": rel or tc.get("classname"), "name": name,
                      "outcome": _outcome(tc), "seconds": round(float(tc.get("time", 0)), 3),
                      "cases": sorted(set(cases))})
    return tests


def _junit(xml_dir: Path) -> list[dict]:
    tests, maps = [], {}
    for x in sorted(glob.glob(str(xml_dir / "*.xml"))):
        for tc in ET.parse(x).getroot().iter("testcase"):
            cls = tc.get("classname", "")
            src = JAVA_TESTS / (cls.replace(".", "/") + ".java")
            rel = src.relative_to(ROOT).as_posix() if src.exists() else cls
            if src.exists():
                maps.setdefault(rel, _java_map(src))
            name = tc.get("name", "").split("(")[0].split("[")[0]
            tests.append({"suite": "gradle", "file": rel, "name": tc.get("name", ""),
                          "outcome": _outcome(tc), "seconds": round(float(tc.get("time", 0)), 3),
                          "cases": sorted(set(maps.get(rel, {}).get(name, []) + _linked(rel, name)))})
    return tests


def _run(suite, tests, command, started, commit):
    by = lambda o: sum(t["outcome"] == o for t in tests)
    return {"suite": suite, "command": command, "started": started, "commit": commit, "tests": len(tests),
            "passed": by("passed"), "failed": by("failed") + by("error"), "skipped": by("skipped"),
            "seconds": round(sum(t["seconds"] for t in tests), 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pytest-xml", type=Path, default=ROOT / "data" / "test-results" / "pytest.xml")
    ap.add_argument("--gradle-dir", type=Path, default=ROOT / "android" / "app" / "build" / "test-results" / "testDebugUnitTest")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--started", default="", help="when the runs started (ISO 8601)")
    a = ap.parse_args()
    py, jv = _pytest(a.pytest_xml), _junit(a.gradle_dir)
    data = {"runs": [_run("pytest", py, "server/.venv/bin/python -m pytest", a.started, a.commit),
                     _run("gradle", jv, "./gradlew :app:testDebugUnitTest", a.started, a.commit)],
            "tests": py + jv}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    for r in data["runs"]:
        print(f"{r['suite']}: {r['tests']} tests, {r['passed']} passed, {r['failed']} failed, {r['skipped']} skipped")
    print(f"linked to cases: {sum(bool(t['cases']) for t in data['tests'])} of {len(data['tests'])}; wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""The test case specification (docs/test-cases/*.yaml) must stay complete and traceable."""
import re

import pytest
import yaml

from contract import ROOT

SPEC_DIR = ROOT / "docs" / "test-cases"
REQS = yaml.safe_load((SPEC_DIR / "requirements.yaml").read_text(encoding="utf-8"))
SPEC = yaml.safe_load((SPEC_DIR / "test-cases.yaml").read_text(encoding="utf-8"))
CASES = SPEC["cases"]
REQ_IDS = [r["id"] for s in REQS["sections"] for r in s["requirements"]]
REMOVED = {r["id"] for r in REQS["removed"]}
CASE_IDS = [c["id"] for c in CASES]
ID_FORMAT = re.compile(r"^TC-([A-Z]+)-\d{2}$")
RUBRIC_FIELDS = ("id", "title", "dependency", "input", "steps", "expected")


def test_requirement_ids_are_unique_and_not_removed():
    assert len(REQ_IDS) == len(set(REQ_IDS))
    assert not REMOVED & set(REQ_IDS)


def test_every_requirement_has_a_test_case():
    cited = {r for c in CASES for r in c["requirements"]}
    assert [r for r in REQ_IDS if r not in cited] == []


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_case_cites_only_current_requirements(case):
    assert case["requirements"], "a case must verify at least one requirement"
    assert [r for r in case["requirements"] if r in REMOVED] == [], "cites a requirement struck in Rev 2"
    assert [r for r in case["requirements"] if r not in REQ_IDS] == [], "cites an unknown requirement"
    assert len(case["requirements"]) == len(set(case["requirements"]))


def test_case_ids_are_unique_and_well_formed():
    assert len(CASE_IDS) == len(set(CASE_IDS))
    for i in CASE_IDS:
        m = ID_FORMAT.match(i)
        assert m and m.group(1) in SPEC["sections"], i


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_case_has_every_rubric_field(case):
    for field in RUBRIC_FIELDS:
        assert case.get(field), f"{case['id']} has no {field}"
    assert all(str(s).strip() for s in case["steps"]) and all(str(e).strip() for e in case["expected"])


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_case_classification_uses_defined_values(case):
    assert case["priority"] in {p["id"] for p in SPEC["priorities"]}
    assert case["level"] in {lv["id"] for lv in SPEC["levels"]}
    assert case["method"] in {"Automated", "Manual"}
    assert case["status"] in {"Planned", "Partially implemented", "Implemented"}
    envs = {e["id"] for e in SPEC["environments"]}
    assert set(case["environment"].split(" + ")) <= envs, case["environment"]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_dependencies_and_fixtures_resolve(case):
    text = " ".join([case["dependency"], case["input"]])
    assert set(re.findall(r"TC-[A-Z]+-\d{2}", text)) <= set(CASE_IDS)
    assert case["id"] not in re.findall(r"TC-[A-Z]+-\d{2}", case["dependency"])
    fixtures = {f["id"] for f in SPEC["fixtures"]}
    assert set(re.findall(r"\bF\d\b", text)) <= fixtures


@pytest.fixture(scope="module")
def build_spec_module():
    pytest.importorskip("reportlab")
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_spec", SPEC_DIR / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dependency_order_is_acyclic_and_complete(build_spec_module):
    order, deps = build_spec_module.case_order(CASES)
    assert sorted(order) == sorted(CASE_IDS)
    position = {c: n for n, c in enumerate(order)}
    for case, needs in deps.items():
        assert all(position[d] < position[case] for d in needs), case


def test_pdf_builds(build_spec_module, tmp_path):
    out = build_spec_module.build(tmp_path / "spec.pdf")
    assert out.stat().st_size > 50_000


def test_tests_cite_only_cases_that_exist():
    files = [*(ROOT / "tests").rglob("*.py"), *(ROOT / "android/app/src/test").rglob("*.java")]
    cited = {(p.name, i) for p in files for i in re.findall(r"TC-[A-Z]+-\d{2}", p.read_text(encoding="utf-8"))}
    assert cited and sorted(c for c in cited if c[1] not in CASE_IDS) == []

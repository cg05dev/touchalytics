"""The Android extractor must agree with the contract (TC-FX-02) and its fixture must be current (TC-FX-06)."""
import json
import re

from contract import FEATURE_ORDER, PHASE1_FEATURES, ROOT
from generate_extractor_fixture import MAX_POINTS, MIN_POINTS, OUT, SEED, STROKES, render

FEATURE_NAME_JAVA = ROOT / "android/app/src/main/java/com/project/touchalytics/features/FeatureName.java"
ENTRY = re.compile(r'^\s+([A-Z0-9_]+)\("(\w+)", (true|false)\)[,;]', re.MULTILINE)


def java_features() -> list[tuple[str, str, bool]]:
    return [(c, n, p == "true") for c, n, p in ENTRY.findall(FEATURE_NAME_JAVA.read_text(encoding="utf-8"))]


def test_java_enum_lists_the_contract_features_in_order():
    assert [n for _, n, _ in java_features()] == FEATURE_ORDER


def test_java_enum_marks_exactly_the_phase1_features():
    assert [n for _, n, p in java_features() if p] == PHASE1_FEATURES


def test_java_constant_names_match_json_names():
    for const, name, _ in java_features():
        assert const.replace("_", "") == name.upper(), (const, name)


def test_fixture_is_the_one_the_case_specifies():
    """TC-FX-06: 1,000 strokes of 4-200 points, seed 42."""
    data = json.loads(OUT.read_text(encoding="utf-8"))
    assert (SEED, STROKES, MIN_POINTS, MAX_POINTS) == (42, 1000, 4, 200)
    assert len(data["strokes"]) == 1000 and data["seed"] == 42
    sizes = [len(s["points"]) for s in data["strokes"] if s["rejected"] is None]
    assert min(sizes) == 4 and max(sizes) >= 190


def test_committed_fixture_matches_the_reference_implementation():
    assert OUT.read_text(encoding="utf-8") == render(), (
        "android/app/src/test/resources/extractor-reference.json is stale: "
        "run server/.venv/bin/python tests/generate_extractor_fixture.py"
    )

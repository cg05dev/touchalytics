"""Contract tests: api/openapi.yaml is valid and agrees with db/schema.sql.

These need no database. They catch the drift the design calls out (SDD 11.1, Req 10.2,
10.6): a feature renamed, reordered, or dropped in one place but not the other.
"""
import re

import pytest
from openapi_spec_validator import validate

from contract import (
    FEATURE_COLUMNS,
    FEATURE_ORDER,
    PHASE1_COLUMNS,
    PHASE1_FEATURES,
    PHASE1_REQUIREMENT_NAMES,
    PHASE2_ONLY_COLUMNS,
    feature_vector_schema,
    load_openapi,
    load_schema_sql,
    to_snake,
)


def test_openapi_document_is_valid():
    validate(load_openapi())


def test_feature_vector_has_30_required_features_in_order():
    fv = feature_vector_schema()
    assert len(FEATURE_ORDER) == 30
    assert fv["required"] == FEATURE_ORDER, "required list must match property order"
    assert fv["additionalProperties"] is False


def test_feature_requirement_numbers_run_1_to_30_in_order():
    props = feature_vector_schema()["properties"]
    numbers = [props[name]["x-requirement"] for name in FEATURE_ORDER]
    assert numbers == [f"3.4.1.3.{i}" for i in range(1, 31)]


def test_phase1_subset_matches_requirement_3_4_1_2():
    assert set(PHASE1_FEATURES) == PHASE1_REQUIREMENT_NAMES
    assert len(PHASE1_FEATURES) == 11


@pytest.mark.parametrize(
    "camel, snake",
    [
        ("startX", "start_x"),
        ("pairwiseVelocity20", "pairwise_velocity_20"),
        ("medianVelocityLast3", "median_velocity_last_3"),
        ("medianAccelerationFirst5", "median_acceleration_first_5"),
        ("directionEndToEnd", "direction_end_to_end"),
        ("deviation80", "deviation_80"),
    ],
)
def test_to_snake(camel, snake):
    assert to_snake(camel) == snake


def _strokes_feature_columns_from_sql() -> list[tuple[str, int]]:
    """(column, number) pairs from the annotated feature block of the strokes table."""
    sql = load_schema_sql()
    return [
        (m.group(1), int(m.group(2)))
        for m in re.finditer(r"^\s+(\w+)\s+DOUBLE NULL,\s+--\s+(\d+)\b", sql, re.MULTILINE)
    ]


def test_strokes_columns_follow_feature_order():
    cols = _strokes_feature_columns_from_sql()
    assert [c for c, _ in cols] == FEATURE_COLUMNS
    assert [n for _, n in cols] == list(range(1, 31))


def _check_constraint_columns(name: str) -> list[str]:
    sql = load_schema_sql()
    m = re.search(rf"CONSTRAINT {name} CHECK \((.*?)\n    \)", sql, re.DOTALL)
    assert m, f"constraint {name} not found"
    return re.findall(r"(\w+) IS (?:NOT )?NULL", m.group(1))


def test_phase2_complete_check_covers_all_30_features():
    assert sorted(_check_constraint_columns("chk_strokes_phase2_complete")) == sorted(FEATURE_COLUMNS)


def test_legacy_checks_split_features_into_phase1_and_phase2_only():
    assert sorted(_check_constraint_columns("chk_strokes_legacy_has_phase1")) == sorted(PHASE1_COLUMNS)
    assert sorted(_check_constraint_columns("chk_strokes_legacy_new_features_null")) == sorted(
        PHASE2_ONLY_COLUMNS
    )


def test_retrain_requires_admin_token_and_documents_401():
    spec = load_openapi()
    retrain = spec["paths"]["/model/retrain"]["post"]
    assert retrain["security"] == [{"adminToken": []}]
    assert "401" in retrain["responses"]
    scheme = spec["components"]["securitySchemes"]["adminToken"]
    assert (scheme["type"], scheme["in"], scheme["name"]) == ("apiKey", "header", "X-Admin-Token")
    assert "UNAUTHORIZED" in spec["components"]["schemas"]["Error"]["properties"]["error"]["enum"]


def test_only_retrain_is_guarded():
    spec = load_openapi()
    guarded = [
        f"{method.upper()} {path}"
        for path, ops in spec["paths"].items()
        for method, op in ops.items()
        if isinstance(op, dict) and "security" in op
    ]
    assert guarded == ["POST /model/retrain"]
    assert "security" not in spec  # no global requirement


def test_decision_ids_cited_in_contract_exist_in_decision_log():
    from contract import ROOT

    cited = set(re.findall(r"decisions\.md (D\d+)", (ROOT / "api" / "openapi.yaml").read_text()))
    logged = set(re.findall(r"^### (D\d+)\.", (ROOT / "docs" / "decisions.md").read_text(), re.MULTILINE))
    assert cited, "expected the contract to cite decisions"
    assert cited <= logged, f"cited but not logged: {sorted(cited - logged)}"


def test_seeded_use_cases_match_contract_examples():
    sql = load_schema_sql()
    seeded = re.findall(r"^\s+\('([a-z0-9-]+)',", sql, re.MULTILINE)
    examples = load_openapi()["components"]["schemas"]["UseCaseName"]["examples"]
    assert seeded == examples == ["news", "image-comparison", "swipe-game"]

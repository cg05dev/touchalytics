"""The service's feature list must match the contract and the schema exactly (TC-FX-02, Req 3.4.5)."""
import re

from contract import FEATURE_COLUMNS, FEATURE_ORDER, PHASE1_FEATURES, feature_vector_schema, load_schema_sql
from touchalytics_server import features as server


def test_feature_order_matches_contract():
    assert list(server.FEATURE_ORDER) == FEATURE_ORDER


def test_phase1_subset_matches_contract():
    assert list(server.PHASE1_FEATURES) == PHASE1_FEATURES


def test_columns_match_contract_and_schema():
    assert list(server.FEATURE_COLUMNS) == FEATURE_COLUMNS
    body = load_schema_sql().split("CREATE TABLE strokes", 1)[1].split(") ENGINE", 1)[0]
    declared = re.findall(r"^\s+([a-z0-9_]+)\s+DOUBLE NULL", body, re.MULTILINE)
    assert declared == FEATURE_COLUMNS


def test_value_constraints_match_contract():
    props = feature_vector_schema()["properties"]
    assert server.NON_NEGATIVE == {k for k, v in props.items() if v.get("minimum") == 0}
    assert server.AT_MOST_ONE == {k for k, v in props.items() if v.get("maximum") == 1}
    assert server.PHONE_ORIENTATIONS == set(props["phoneOrientation"]["enum"])
    assert {k for k, v in props.items() if v["type"] == "integer"} == {"phoneOrientation"}

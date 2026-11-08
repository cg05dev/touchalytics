"""Shared access to the REST contract (api/openapi.yaml) and the schema (db/schema.sql).

The contract is the single source of truth for feature names and order (Req 3.4.5).
"""
from __future__ import annotations

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "api" / "openapi.yaml"
SCHEMA_PATH = ROOT / "db" / "schema.sql"

# Req 3.4.1.2: the 11 Phase 1 features retained as a subset.
PHASE1_REQUIREMENT_NAMES = {
    "strokeDuration", "midStrokeArea", "midStrokePressure", "directionEndToEnd",
    "averageDirection", "averageVelocity", "pairwiseVelocity50",
    "startX", "startY", "stopX", "stopY",
}


def load_openapi() -> dict:
    with OPENAPI_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_schema_sql() -> str:
    return SCHEMA_PATH.read_text(encoding="utf-8")


def feature_vector_schema() -> dict:
    return load_openapi()["components"]["schemas"]["FeatureVector"]


def to_snake(name: str) -> str:
    """camelCase feature name -> snake_case column (pairwiseVelocity20 -> pairwise_velocity_20)."""
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    s = re.sub(r"(?<=[A-Za-z])(\d+)", r"_\1", s)
    return s.lower()


_FV = feature_vector_schema()
FEATURE_ORDER: list[str] = list(_FV["properties"])
PHASE1_FEATURES: list[str] = [k for k, v in _FV["properties"].items() if v.get("x-phase1")]
PHASE2_ONLY_FEATURES: list[str] = [k for k in FEATURE_ORDER if k not in PHASE1_FEATURES]
FEATURE_COLUMNS: list[str] = [to_snake(k) for k in FEATURE_ORDER]
PHASE1_COLUMNS: list[str] = [to_snake(k) for k in PHASE1_FEATURES]
PHASE2_ONLY_COLUMNS: list[str] = [to_snake(k) for k in PHASE2_ONLY_FEATURES]

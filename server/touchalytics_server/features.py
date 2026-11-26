"""The 30 stroke features: names, database columns and value constraints.

The order is the canonical FEATURE_ORDER of the REST contract (`FeatureVector` in
api/openapi.yaml, Req 3.4.5). tests/server/test_features.py fails if anything here drifts from
the contract or from db/schema.sql.
"""
from __future__ import annotations

import re

FEATURE_ORDER: tuple[str, ...] = (
    "startX", "startY", "stopX", "stopY",
    "midStrokePressure", "midStrokeArea", "midStrokeFingerOrientation",
    "directionEndToEnd", "averageDirection", "averageVelocity", "strokeDuration",
    "endToEndDistance", "trajectoryLength", "endToEndRatio",
    "pairwiseVelocity20", "pairwiseVelocity50", "pairwiseVelocity80",
    "pairwiseAcceleration20", "pairwiseAcceleration50", "pairwiseAcceleration80",
    "medianVelocityLast3", "medianAccelerationFirst5",
    "largestDeviation", "deviation20", "deviation50", "deviation80",
    "meanResultantLength", "interStrokeTime", "fingerOrientationChange", "phoneOrientation",
)

# The 11 Phase 1 features kept as a subset for the baseline (Req 3.4.1.2).
PHASE1_FEATURES: tuple[str, ...] = (
    "startX", "startY", "stopX", "stopY", "midStrokePressure", "midStrokeArea",
    "directionEndToEnd", "averageDirection", "averageVelocity", "strokeDuration",
    "pairwiseVelocity50",
)

# Value constraints from the contract, beyond "a finite number".
NON_NEGATIVE: frozenset[str] = frozenset({
    "strokeDuration", "endToEndDistance", "trajectoryLength", "largestDeviation",
    "deviation20", "deviation50", "deviation80", "meanResultantLength", "interStrokeTime",
})
AT_MOST_ONE: frozenset[str] = frozenset({"meanResultantLength"})
PHONE_ORIENTATIONS: frozenset[int] = frozenset({0, 1, 2, 3})


def to_column(name: str) -> str:
    """camelCase feature name -> snake_case column (pairwiseVelocity20 -> pairwise_velocity_20)."""
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    s = re.sub(r"(?<=[A-Za-z])(\d+)", r"_\1", s)
    return s.lower()


FEATURE_COLUMNS: tuple[str, ...] = tuple(to_column(n) for n in FEATURE_ORDER)

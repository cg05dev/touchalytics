"""docs/feature-definitions.md, tests/reference_features.py and the contract must agree."""
import math
import re

import pytest

from contract import FEATURE_ORDER, ROOT
from reference_features import (
    EXAMPLE_PHONE_ORIENTATION,
    EXAMPLE_POINTS,
    EXAMPLE_PREVIOUS_STROKE_END_T,
    Point,
    Rejected,
    clean,
    extract,
    percentile,
)

DOC = ROOT / "docs" / "feature-definitions.md"
ROW = re.compile(r"^\| (\d+) \| `(\w+)` \|.*\|\s*(-?[0-9.]+)\s*\|\s*$", re.MULTILINE)


def doc_rows() -> list[tuple[int, str, float]]:
    return [(int(n), name, float(v)) for n, name, v in ROW.findall(DOC.read_text(encoding="utf-8"))]


def example() -> dict[str, float]:
    return extract(EXAMPLE_POINTS, EXAMPLE_PREVIOUS_STROKE_END_T, EXAMPLE_PHONE_ORIENTATION)


def test_doc_lists_all_30_features_in_contract_order():
    rows = doc_rows()
    assert [n for n, _, _ in rows] == list(range(1, 31))
    assert [name for _, name, _ in rows] == FEATURE_ORDER


def test_reference_returns_features_in_contract_order():
    assert list(example()) == FEATURE_ORDER


@pytest.mark.parametrize("number, name, documented", doc_rows())
def test_doc_example_matches_reference(number, name, documented):
    assert math.isclose(example()[name], documented, rel_tol=1e-8, abs_tol=1e-12), (
        f"feature {number} {name}: doc says {documented}, reference computes {example()[name]!r}"
    )


@pytest.mark.parametrize(
    "values, p, expected",
    [
        ([5.0, 8.4853, 5.8310], 50, 5.8310),
        ([1.0, 2.0, 3.0, 4.0], 20, 1.6),
        ([1.0, 2.0, 3.0, 4.0], 80, 3.4),
        ([7.0], 80, 7.0),
        ([4.0, 1.0], 50, 2.5),
    ],
)
def test_percentile_is_linear_interpolation(values, p, expected):
    assert percentile(values, p) == pytest.approx(expected)


def test_cleaning_drops_repeated_and_backwards_timestamps():
    pts = [Point(0, 0, t, 1, 1, 0) for t in (0, 5, 5, 3, 9)]
    assert [p.t for p in clean(pts)] == [0, 5, 9]


def line(n: int, dx: float = 10.0, dy: float = 0.0) -> list[Point]:
    return [Point(i * dx, i * dy, i * 10.0, 0.5, 0.1, 0.0) for i in range(n)]


def test_three_points_are_rejected():
    with pytest.raises(Rejected, match="fewer than 4"):
        extract(line(3), None, 0)


def test_four_points_after_cleaning_are_needed():
    pts = line(4)
    pts.insert(2, pts[1])  # five raw points, four after cleaning: accepted
    extract(pts, None, 0)
    with pytest.raises(Rejected):
        extract(line(4)[:3] + [line(4)[2]], None, 0)  # four raw, three after cleaning


def test_closed_loop_stroke_is_rejected():
    pts = [Point(0, 0, 0, 1, 1, 0), Point(10, 0, 10, 1, 1, 0), Point(10, 10, 20, 1, 1, 0), Point(0, 0, 30, 1, 1, 0)]
    with pytest.raises(Rejected, match="end-to-end"):
        extract(pts, None, 0)


def test_first_stroke_of_session_has_zero_inter_stroke_time():
    assert extract(line(5), None, 0)["interStrokeTime"] == 0.0


def test_straight_stroke_has_zero_deviation_and_unit_resultant_length():
    f = extract(line(6, dx=3, dy=4), None, 1)
    assert f["largestDeviation"] == pytest.approx(0.0)
    assert f["meanResultantLength"] == pytest.approx(1.0)
    assert f["endToEndRatio"] == pytest.approx(1.0)
    assert f["phoneOrientation"] == 1.0


def test_average_direction_is_circular_not_arithmetic():
    # Segments just above and just below the negative x axis (about +pi and -pi).
    # An arithmetic mean gives about 0, pointing the wrong way; the circular mean gives about pi.
    pts = [Point(0, 0, 0, 1, 1, 0), Point(-10, 0.1, 10, 1, 1, 0), Point(-20, 0, 20, 1, 1, 0),
           Point(-30, 0.1, 30, 1, 1, 0), Point(-40, 0, 40, 1, 1, 0)]
    assert abs(extract(pts, None, 0)["averageDirection"]) == pytest.approx(math.pi, abs=0.01)

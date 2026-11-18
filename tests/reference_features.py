"""Reference implementation of the 30 stroke features (docs/feature-definitions.md).

This is the executable form of the written definitions. It exists so that:
  * the worked example in the doc is computed, not hand-typed (tests/test_feature_reference.py),
  * the Android StrokeFeatureExtractor has exact expected values to test against,
  * a later offline recompute from stored touch points uses the same math (SDD 4.2).

It is not used by the app, which extracts features on the device (Req 3.1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class Point:
    x: float            # px
    y: float            # px
    t: float            # ms (MotionEvent event time; any monotonic clock)
    pressure: float
    size: float
    orientation: float  # radians


class Rejected(ValueError):
    """The stroke cannot produce 30 finite features (Req 3.4.2)."""


def percentile(values: list[float], p: float) -> float:
    """Linear interpolation between closest ranks (numpy's default 'linear' method)."""
    s = sorted(values)
    h = (len(s) - 1) * p / 100.0
    lo = math.floor(h)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def clean(points: list[Point]) -> list[Point]:
    """Drop any point whose time is not strictly after the last kept point."""
    kept: list[Point] = []
    for p in points:
        if not kept or p.t > kept[-1].t:
            kept.append(p)
    return kept


def extract(points: list[Point], previous_stroke_end_t: float | None, phone_orientation: int) -> dict[str, float]:
    """Return the 30 features in FEATURE_ORDER, or raise Rejected."""
    pts = clean(points)
    n = len(pts)
    if n < 4:
        raise Rejected(f"fewer than 4 points after cleaning ({n})")

    first, last = pts[0], pts[-1]
    dxs = [pts[i].x - pts[i - 1].x for i in range(1, n)]
    dys = [pts[i].y - pts[i - 1].y for i in range(1, n)]
    dts = [pts[i].t - pts[i - 1].t for i in range(1, n)]
    seg = [math.hypot(dx, dy) for dx, dy in zip(dxs, dys)]
    angles = [math.atan2(dy, dx) for dx, dy in zip(dxs, dys)]

    ex, ey = last.x - first.x, last.y - first.y
    e2e = math.hypot(ex, ey)
    length = sum(seg)
    duration = last.t - first.t
    if e2e == 0:
        raise Rejected("zero-length end-to-end line")
    if length == 0:
        raise Rejected("zero trajectory length")

    vel = [d / dt for d, dt in zip(seg, dts)]                                   # n-1 values
    acc = [(vel[j + 1] - vel[j]) / ((dts[j] + dts[j + 1]) / 2) for j in range(n - 2)]  # n-2 values
    dev = [abs(ex * (p.y - first.y) - ey * (p.x - first.x)) / e2e for p in pts[1:-1]]  # interior
    sum_cos = sum(math.cos(a) for a in angles)
    sum_sin = sum(math.sin(a) for a in angles)
    mid = pts[n // 2]

    inter = 0.0 if previous_stroke_end_t is None else first.t - previous_stroke_end_t
    if inter < 0:
        raise Rejected("stroke starts before the previous one ended")

    f = {
        "startX": first.x,
        "startY": first.y,
        "stopX": last.x,
        "stopY": last.y,
        "midStrokePressure": mid.pressure,
        "midStrokeArea": mid.size,
        "midStrokeFingerOrientation": mid.orientation,
        "directionEndToEnd": math.atan2(ey, ex),
        "averageDirection": math.atan2(sum_sin, sum_cos),
        "averageVelocity": length / duration,
        "strokeDuration": duration,
        "endToEndDistance": e2e,
        "trajectoryLength": length,
        "endToEndRatio": e2e / length,
        "pairwiseVelocity20": percentile(vel, 20),
        "pairwiseVelocity50": percentile(vel, 50),
        "pairwiseVelocity80": percentile(vel, 80),
        "pairwiseAcceleration20": percentile(acc, 20),
        "pairwiseAcceleration50": percentile(acc, 50),
        "pairwiseAcceleration80": percentile(acc, 80),
        "medianVelocityLast3": median(vel[-3:]),
        "medianAccelerationFirst5": median(acc[:5]),
        "largestDeviation": max(dev),
        "deviation20": percentile(dev, 20),
        "deviation50": percentile(dev, 50),
        "deviation80": percentile(dev, 80),
        "meanResultantLength": math.hypot(sum_cos, sum_sin) / (n - 1),
        "interStrokeTime": inter,
        "fingerOrientationChange": last.orientation - first.orientation,
        "phoneOrientation": float(phone_orientation),
    }
    if not all(math.isfinite(v) for v in f.values()):
        raise Rejected("non-finite feature value")
    return f


# The worked example in docs/feature-definitions.md.
EXAMPLE_POINTS = [
    Point(100.0, 200.0, 1000.0, 0.50, 0.10, 0.0),
    Point(130.0, 240.0, 1010.0, 0.60, 0.12, 0.1),
    Point(130.0, 240.0, 1010.0, 0.99, 0.99, 0.9),   # repeated timestamp: dropped by cleaning
    Point(190.0, 300.0, 1020.0, 0.70, 0.14, 0.2),
    Point(250.0, 400.0, 1040.0, 0.65, 0.13, 0.3),
]
EXAMPLE_PREVIOUS_STROKE_END_T = 600.0
EXAMPLE_PHONE_ORIENTATION = 0

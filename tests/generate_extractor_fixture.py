"""Write the Android extractor's reference fixture (test case TC-FX-06).

    server/.venv/bin/python tests/generate_extractor_fixture.py

Generates strokes with a fixed seed, runs them through tests/reference_features.py, and writes
android/app/src/test/resources/extractor-reference.json. StrokeFeatureExtractorTest replays every
stroke and must agree on every value (or on the rejection). tests/test_android_extractor.py fails
if the committed file is out of date with the reference.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import FEATURE_ORDER, ROOT  # noqa: E402
from reference_features import Point, Rejected, extract  # noqa: E402

OUT = ROOT / "android" / "app" / "src" / "test" / "resources" / "extractor-reference.json"
SEED = 42
STROKES = 1000
MIN_POINTS, MAX_POINTS = 4, 200


def swipe(rng: random.Random) -> list[list[float]]:
    """A plausible finger swipe: a curved path, uneven sampling, noisy pressure and size."""
    # Log-uniform: short strokes are the common and the delicate case, and it keeps the file small.
    n = round(math.exp(rng.uniform(math.log(MIN_POINTS), math.log(MAX_POINTS))))
    x0, y0 = rng.uniform(0, 1080), rng.uniform(0, 2340)
    heading = rng.uniform(-math.pi, math.pi)
    curve = rng.uniform(-0.08, 0.08)
    speed = rng.uniform(0.3, 6.0)                      # px/ms
    x, y, t = x0, y0, rng.randint(10_000, 1_000_000)
    pressure, size, orient = rng.uniform(0.2, 1.0), rng.uniform(0.02, 0.3), rng.uniform(-1.5, 1.5)
    pts = []
    for _ in range(n):
        pts.append([round(x, 1), round(y, 1), t, round(pressure, 3), round(size, 3), round(orient, 3)])
        dt = rng.choice([4, 8, 8, 8, 16, 17]) if rng.random() > 0.05 else 0   # 0 = repeated timestamp
        heading += curve + rng.gauss(0, 0.05)
        step = speed * max(dt, 1) * rng.uniform(0.6, 1.4)
        x += step * math.cos(heading)
        y += step * math.sin(heading)
        t += dt
        pressure = min(1.0, max(0.05, pressure + rng.gauss(0, 0.03)))
        size = min(1.0, max(0.01, size + rng.gauss(0, 0.01)))
        orient += rng.gauss(0, 0.02)
    return pts


def degenerate(rng: random.Random, kind: int) -> list[list[float]]:
    """Strokes the extractor must reject."""
    if kind == 0:   # three points
        return [[10.0 * i, 0.0, 1000 + 10 * i, 0.5, 0.1, 0.0] for i in range(3)]
    if kind == 1:   # five raw points, three after cleaning
        return [[0.0, 0.0, 0, 0.5, 0.1, 0.0], [5.0, 0.0, 0, 0.5, 0.1, 0.0], [10.0, 0.0, 10, 0.5, 0.1, 0.0],
                [15.0, 0.0, 10, 0.5, 0.1, 0.0], [20.0, 0.0, 20, 0.5, 0.1, 0.0]]
    if kind == 2:   # closed loop: first and last points coincide
        s = rng.uniform(5, 50)
        return [[0.0, 0.0, 0, 0.5, 0.1, 0.0], [s, 0.0, 8, 0.5, 0.1, 0.0], [s, s, 16, 0.5, 0.1, 0.0],
                [0.0, 0.0, 24, 0.5, 0.1, 0.0]]
    # finger held still: no movement at all
    return [[300.0, 300.0, 8 * i, 0.5, 0.1, 0.0] for i in range(6)]


def build() -> dict:
    rng = random.Random(SEED)
    strokes = []
    for i in range(STROKES):
        pts = degenerate(rng, (i // 20 * 2 + i % 20) % 4) if i % 20 in (0, 1) else swipe(rng)
        first_t = min(p[2] for p in pts)
        r = rng.random()
        previous = None if r < 0.2 else first_t - rng.randint(0, 3000) if r < 0.95 else first_t + 5
        orientation = rng.randint(0, 3)
        try:
            f = extract([Point(*p) for p in pts], previous, orientation)
            features, rejected = [f[k] for k in FEATURE_ORDER], None
        except Rejected as e:
            features, rejected = None, str(e)
        strokes.append({"points": pts, "previousStrokeEndT": previous, "phoneOrientation": orientation,
                        "features": features, "rejected": rejected})
    return {"generator": "tests/generate_extractor_fixture.py", "seed": SEED, "featureOrder": FEATURE_ORDER,
            "strokes": strokes}


def render() -> str:
    return json.dumps(build(), separators=(",", ":"), allow_nan=False) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    data = json.loads(OUT.read_text(encoding="utf-8"))
    rejected = sum(1 for s in data["strokes"] if s["rejected"])
    print(f"{OUT.relative_to(ROOT)}: {len(data['strokes'])} strokes, {rejected} rejected, "
          f"{OUT.stat().st_size // 1024} KiB")

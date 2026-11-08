# Stroke feature definitions

The exact formulas for the 30 Touchalytics features (Req 3.4.1.3.1–30). Names and order come
from `FeatureVector` in [`api/openapi.yaml`](../api/openapi.yaml). Where Frank et al. name a feature
without a formula, the choice made here is marked **Decision**. If the course copy of the paper's
table contradicts this file, the paper governs (Req 3.4.1.1); fix this file and the extractor
together.

The executable version is [`tests/reference_features.py`](../tests/reference_features.py).
`tests/test_feature_reference.py` checks that the worked example below matches it. The Android
`StrokeFeatureExtractor` must produce the same values for the same points.

## 1. Input

A stroke is every sample from `ACTION_DOWN` to `ACTION_UP`, including the historical samples
batched into each `ACTION_MOVE` (Req 2.4.5.2). Each sample *pₖ* has x, y (px, view coordinates),
t (ms, `MotionEvent` event time), pressure *P*, size *S* and orientation *O* (radians). Also
recorded: the display rotation at `ACTION_DOWN`, and the end time of this user's previous accepted
stroke in the session.

## 2. Cleaning and rejection

1. **Drop repeated timestamps.** Keep a point only if its t is strictly greater than the last
   kept point's t. This guarantees every Δt > 0.
2. Number the kept points *p₀ … pₙ₋₁*. **Reject** the stroke (it is not uploaded or counted) if:
   - *n* < 4 (Req 4.4.2.1), or
   - the end-to-end distance *D* = 0 (direction and deviation are undefined), or
   - the trajectory length *L* = 0, or
   - any feature is NaN or infinite (Req 3.4.2).

## 3. Building blocks

For each segment *i* = 1 … *n*−1:

- Δxᵢ = xᵢ − xᵢ₋₁, Δyᵢ = yᵢ − yᵢ₋₁, Δtᵢ = tᵢ − tᵢ₋₁
- length dᵢ = √(Δxᵢ² + Δyᵢ²), angle θᵢ = atan2(Δyᵢ, Δxᵢ)
- **pairwise velocity** vᵢ = dᵢ / Δtᵢ (px/ms), giving *n*−1 values

For *j* = 1 … *n*−2:

- **pairwise acceleration** aⱼ = (vⱼ₊₁ − vⱼ) / ((Δtⱼ + Δtⱼ₊₁) / 2) (px/ms²), giving *n*−2 values.
  This is the change in velocity divided by the time between the two segment midpoints, and it is
  signed (deceleration is negative). **Decision.**

End-to-end line: E = (Eₓ, Eᵧ) = (xₙ₋₁ − x₀, yₙ₋₁ − y₀), with D = |E|.

**Deviation** of an interior point *pₖ* (*k* = 1 … *n*−2) from the end-to-end line:
devₖ = |Eₓ·(yₖ − y₀) − Eᵧ·(xₖ − x₀)| / D, giving *n*−2 values. The first and last points are
excluded because their deviation is always 0, which would drag the low percentiles to 0 on short
strokes. **Decision.**

**Percentile** *p* of *m* values: sort them as s₀ … sₘ₋₁, let h = (*m*−1)·*p*/100, and take
s⌊h⌋ + (h − ⌊h⌋)·(s⌊h⌋+1 − s⌊h⌋). This is linear interpolation, numpy's default. The median is
percentile 50.

**Mid point:** index *m* = ⌊*n*/2⌋ (0-based).

## 4. The 30 features

The Example column is the worked stroke in Section 5.

| # | Feature | Definition | Unit | Example |
|---|---|---|---|---|
| 1 | `startX` | x₀ | px | 100 |
| 2 | `startY` | y₀ | px | 200 |
| 3 | `stopX` | xₙ₋₁ | px | 250 |
| 4 | `stopY` | yₙ₋₁ | px | 400 |
| 5 | `midStrokePressure` | Pₘ | — | 0.7 |
| 6 | `midStrokeArea` | Sₘ (MotionEvent size, i.e. normalized contact area) | — | 0.14 |
| 7 | `midStrokeFingerOrientation` | Oₘ | rad | 0.2 |
| 8 | `directionEndToEnd` | atan2(Eᵧ, Eₓ). Screen y points down, so a downward swipe is positive. | rad | 0.9272952180 |
| 9 | `averageDirection` | atan2(Σ sin θᵢ, Σ cos θᵢ), the circular mean of the segment angles | rad | 0.9143891222 |
| 10 | `averageVelocity` | L / T | px/ms | 6.286796291 |
| 11 | `strokeDuration` | T = tₙ₋₁ − t₀ | ms | 40 |
| 12 | `endToEndDistance` | D = \|E\| | px | 250 |
| 13 | `trajectoryLength` | L = Σ dᵢ | px | 251.4718516 |
| 14 | `endToEndRatio` | D / L | — | 0.9941470521 |
| 15 | `pairwiseVelocity20` | 20th percentile of vᵢ | px/ms | 5.332380758 |
| 16 | `pairwiseVelocity50` | 50th percentile of vᵢ | px/ms | 5.830951895 |
| 17 | `pairwiseVelocity80` | 80th percentile of vᵢ | px/ms | 7.423549582 |
| 18 | `pairwiseAcceleration20` | 20th percentile of aⱼ | px/ms² | -0.07185861142 |
| 19 | `pairwiseAcceleration50` | 50th percentile of aⱼ | px/ms² | 0.0857864194 |
| 20 | `pairwiseAcceleration80` | 80th percentile of aⱼ | px/ms² | 0.2434314502 |
| 21 | `medianVelocityLast3` | median of the last min(3, *n*−1) velocities. **Decision**: three velocities, so the median is a real sample and is not distorted by the lift-off spike. | px/ms | 5.830951895 |
| 22 | `medianAccelerationFirst5` | median of the first min(5, *n*−2) accelerations. **Decision**: the paper's "first 5 points" read as the first 5 acceleration samples. | px/ms² | 0.0857864194 |
| 23 | `largestDeviation` | max devₖ | px | 12 |
| 24 | `deviation20` | 20th percentile of devₖ | px | 2.4 |
| 25 | `deviation50` | 50th percentile of devₖ | px | 6 |
| 26 | `deviation80` | 80th percentile of devₖ | px | 9.6 |
| 27 | `meanResultantLength` | √((Σ cos θᵢ)² + (Σ sin θᵢ)²) / (*n*−1): 1 = straight, 0 = scattered | — | 0.9949632922 |
| 28 | `interStrokeTime` | t₀ − (end t of this user's previous *accepted* stroke in this login session). 0 for the first stroke after login or re-login (Req 3.3.4). A change of use case does not reset it (Req 2.4.3.1). No cap. **Decision.** | ms | 400 |
| 29 | `fingerOrientationChange` | Oₙ₋₁ − O₀ | rad | 0.3 |
| 30 | `phoneOrientation` | display rotation at `ACTION_DOWN`: 0, 1, 2, 3 = `Surface.ROTATION_0/90/180/270` | — | 0 |

## 5. Worked example

Five raw samples. The third repeats the second's timestamp, so cleaning drops it and *n* = 4.
The previous accepted stroke ended at t = 600; the phone is in portrait (rotation 0).

| raw | x | y | t | P | S | O | |
|---|---|---|---|---|---|---|---|
| 0 | 100 | 200 | 1000 | 0.50 | 0.10 | 0.0 | |
| 1 | 130 | 240 | 1010 | 0.60 | 0.12 | 0.1 | |
| 2 | 130 | 240 | 1010 | 0.99 | 0.99 | 0.9 | dropped |
| 3 | 190 | 300 | 1020 | 0.70 | 0.14 | 0.2 | mid point (index 2 after cleaning) |
| 4 | 250 | 400 | 1040 | 0.65 | 0.13 | 0.3 | |

Hand check:

- Segments are (30, 40), (60, 60) and (60, 100), with lengths 50, 84.853 and 116.619 and Δt of
  10, 10 and 20 ms.
- Velocities are 5, 8.4853 and 5.8310 px/ms.
- Accelerations are (8.4853 − 5)/10 = 0.34853 and (5.8310 − 8.4853)/15 = −0.17696.
- E = (150, 200) and D = 250. The interior deviations are |150·40 − 200·30|/250 = 0 and
  |150·100 − 200·90|/250 = 12.

With *n* = 4 there are exactly 3 velocities, so `medianVelocityLast3` equals `pairwiseVelocity50`,
and only 2 accelerations, so `medianAccelerationFirst5` equals `pairwiseAcceleration50`.

## 6. Notes for data collection

- **Constant sensors are fine.** Many phones report orientation as 0, and the emulator reports
  pressure as 1. A constant feature carries no information; the scaler leaves it alone.
- **Pixel features depend on the screen.** Collect evaluation data on one physical phone, which
  the impostor handoff test needs anyway. Then position, length and velocity features are
  comparable across users. Never mix emulator strokes into the evaluation (see `deviceModel` in
  the contract).

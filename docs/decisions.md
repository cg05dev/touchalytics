# Design decisions log

Decisions made while implementing Phase 2 where the Requirements Book (Rev 2) and the Software
Design Document were silent or ambiguous. Each entry records the alternatives and why they were
rejected, so it can be folded into the next SDD revision. Change a decision by editing its entry in
a PR, not by silently diverging in code.

Status: **Proposed** entries are awaiting team review (PR #2).

---

### D1. Feature names: Phase 1 camelCase, `pairwiseVelocity50` — Proposed

- **Decision:** JSON feature names keep Phase 1's camelCase (`startX`, `midStrokePressure`, …).
  Phase 1's `pairwiseVelocityPercentile` becomes `pairwiseVelocity50`, next to `…20` and `…80`.
  Database columns are the snake_case form, in the same order.
- **Rejected:** keeping `pairwiseVelocityPercentile`. It names neither which percentile it is nor
  how it relates to the new 20th and 80th. Fully new names would break the link to Phase 1 code and data.
- **Consequence:** the Firebase migration maps `pairwiseVelocityPercentile` → `pairwise_velocity_50`.

### D2. Fewer than two enrolled users: `/authenticate` returns 503 — Proposed

- **Context:** a multi-class classifier cannot be trained on one class. The SDD does not cover the
  period when only one user has reached 50 strokes.
- **Decision:** return 503 `MODEL_UNAVAILABLE`. The app treats it like a network failure: no
  result, not a mismatch (Req 8.4.2.2). The status strip shows "Verification needs a second
  enrolled user" rather than an error.
- **Rejected:** (a) returning `match: true`. This is what Phase 1's KNN effectively did with one
  class, and it is a fake accept. (b) Returning `match: false`, which would lock a legitimate user
  (Req 7.4.6.2 forbids inventing a result). (c) A one-class fallback model: a second algorithm and
  a second evaluation for a state that lasts only until the next user enrolls.

### D3. Unknown user on `/authenticate`: 404 — Proposed

- **Decision:** an unregistered user ID returns 404, as on every other endpoint. A registered user
  under 50 strokes returns 400 `NOT_ENROLLED` (Req 6.4.2.2).
- **Rejected:** 400 for both. It is technically allowed, since an unknown user has fewer than 50
  strokes, but it hides the more likely bug, which is calling with the wrong ID.

### D4. `PUT /strokes/{id}` on a legacy stroke: 409 — Proposed

- **Decision:** legacy rows cannot be updated.
- **Why:** the purpose of `PUT` is storing recomputed features (Req 3.1), and legacy rows have no
  raw points to recompute from. Updating one to 30 features would turn invented data into training
  data (Req 10.6).

### D5. Times: wall clock for strokes, relative ms for points — Proposed

- **Decision:** `startTime` and `endTime` are UTC epoch milliseconds. Point `t` is milliseconds
  since the stroke's first point.
- **Rejected:** raw `MotionEvent` event times. They count from device boot, so they reset on reboot
  and cannot be compared across sessions or devices. Inter-stroke time is computed on the device,
  where one session's event times are consistent.

### D6. Optional `deviceModel` on each stroke — Proposed

- **Decision:** the app sends `Build.MODEL`; it is stored with the stroke.
- **Why:** emulator strokes have constant pressure (the Phase 1 export shows pressure = 1 on all 100
  strokes) and are mouse drags, not finger biometrics. Req 7.2.4 requires evaluating on real
  strokes; this field lets the trainer and the report exclude emulator data.

### D7. Deleting a user cascades to all their data — Proposed

- **Decision:** `ON DELETE CASCADE` from `users` to `strokes`, `touch_points` and `auth_events`.
- **Why:** swipe data is biometric (Req 9.4.1). Removing a participant should be one statement that
  cannot leave orphans.
- **Rejected:** `RESTRICT`. It is safer against accidental deletes, but turns withdrawing a
  participant into a manual multi-table job.

### D8. Baseline: KNN k = 3, unscaled, on the Phase 2 values of the 11 Phase 1 features — Proposed

- **Context:** Req 7.4.5.2 scores the Phase 1 baseline on the same held-out strokes as Phase 2.
  Phase 1's own formulas differed. "Mid-stroke area" was a bounding box in px², pressure was
  averaged over the middle half, and average direction was an arithmetic mean of angles.
- **Decision:** the baseline uses the 11 Phase 1 features as computed by the Phase 2 extractor
  (the SDD already says the `FeatureName` Phase 1 members feed the baseline), with no scaling, as
  Phase 1 ran it. An optional third row, `baselineScaled` (same KNN with StandardScaler),
  separates the gain from scaling from the gain from more features and the SVM.
- **Rejected:** re-implementing Phase 1's exact formulas. The held-out strokes don't have those
  values, so it would mean a second extractor to maintain. It would also conflate formula bugs
  with what Phase 2 actually changed.
- **Also:** legacy Firebase rows are left out of every evaluation. They are emulator data computed
  with the old formulas. Req 7.2.3 only requires them to be available.
- **Report wording:** "the Phase 1 configuration (11 features, KNN k = 3, unscaled)", not
  "Phase 1's code".

### D9. Exact feature formulas — Proposed

- **Decision:** [`feature-definitions.md`](feature-definitions.md) fixes every formula, the
  cleaning and rejection rules, and a worked example. Choices the paper leaves open are marked
  **Decision** there:
  - acceleration over segment midpoints, signed
  - deviation measured on interior points only
  - "last 3 points" read as the last 3 velocities, and "first 5 points" as the first 5 accelerations
  - percentiles by linear interpolation
  - inter-stroke time per login session, uncapped
- **Why:** without one written definition, the Java extractor and any Python recompute will
  disagree silently. `tests/reference_features.py` is the executable version and is tested
  against the document.

### D10. No client authentication; admin token on `POST /model/retrain` only — Proposed

- **Decision:** the API has no client authentication, because the requirements don't call for it.
  `POST /model/retrain` requires `X-Admin-Token` matching the service's `ADMIN_TOKEN` environment
  variable. With no token configured, the endpoint is disabled and training runs from the CLI.
- **Why:** retraining is the one expensive operation, and anyone who can reach the service could
  otherwise trigger it repeatedly. The guard costs one header check.
- **Rejected:** full user authentication (tokens per user). It is scope beyond the requirements
  for a localhost or campus deployment.
- **Limitation to state in the SDD:** anyone who can reach the service can register users, upload
  strokes and query authentication. That is acceptable for a supervised study, not for production.

### D11. Collect evaluation data on one physical phone — Proposed

- **Decision:** all strokes used for the accuracy and lock-policy evaluation (Req 7.4.5, 8.4.5) are
  recorded on one physical Android phone. The emulator is for development only.
- **Why:**
  - Position, length and velocity features are in pixels, so mixing screen sizes would let the
    classifier learn the device instead of the person.
  - The impostor test (Req 8.2.4) hands one device between people anyway.
  - Emulator input is not a finger (D6).

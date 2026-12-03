# Design decisions log

Decisions made while implementing Phase 2 where the Requirements Book (Rev 2) and the Software
Design Document were silent or ambiguous. Each entry records the alternatives and why they were
rejected, so it can be folded into the next SDD revision. Change a decision by editing its entry in
a PR, not by silently diverging in code.

Status: **Proposed** entries are awaiting team review (PR #3). **Accepted** entries were decided
by the team; **Superseded** entries are kept for the record and name their replacement.

---

### D1. Feature names: Phase 1 camelCase, `pairwiseVelocity50` — Proposed

- **Decision:** JSON feature names keep Phase 1's camelCase (`startX`, `midStrokePressure`, …).
  Phase 1's `pairwiseVelocityPercentile` becomes `pairwiseVelocity50`, next to `…20` and `…80`.
  Database columns are the snake_case form, in the same order.
- **Rejected:** keeping `pairwiseVelocityPercentile`. It names neither which percentile it is nor
  how it relates to the new 20th and 80th. Fully new names would break the link to Phase 1 code and data.
- **Consequence:** the Firebase migration maps `pairwiseVelocityPercentile` → `pairwise_velocity_50`.

### D2. Fewer than two enrolled users: `/authenticate` returns 503 — Superseded by D12

> Superseded on 2026-11-26. Per-user models (D12) can serve a single enrolled user, so the
> period this entry covered no longer exists. 503 remains only for "the one retrain did not
> produce a model for this user". Kept for the record.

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

### D12. One Isolation Forest per user instead of a multi-class SVM — Accepted

- **Decided:** 2026-11-26 by the team, adopting Brendan's per-user Isolation Forest
  (`server/isolation.py`) in place of the SDD's multi-class RBF SVM (SDD 8.1 step 4).
- **Context:** a multi-class classifier answers "which enrolled user is this most like?". An
  impostor who never enrolled is always assigned to *some* enrolled user, and with the 3–5 users a
  class study will have, that is the claimed user often enough to matter. It also cannot be
  trained until two users are enrolled (D2). A per-user anomaly detector answers the question
  authentication actually asks: "does this stroke look like user 12?"
- **Decision:**
  - **Model.** For each eligible user, a `StandardScaler` + `IsolationForest` (100 trees,
    `contamination = 0.1`, seed 42) is fitted on that user's training strokes only, on all 30
    features. One model version is one file holding every user's model.
  - **Match rule** (replaces Req 6.3.2): the stroke matches when the claimed user's model scores it
    as an inlier. The response is unchanged: `{match, modelVersion}`.
  - **Evaluation** (replaces the SDD 8.1 formula): each held-out stroke is a genuine claim for its
    own user and an impostor claim against every other user's model. FRR = rejected genuine claims
    / N, FAR = accepted impostor claims / (N(U − 1)), accuracy = 1 − (FAR + FRR) / 2. The Phase 1
    baseline (D8) is scored the same way, which reduces to the SDD's FRR = E/N and
    FAR = E/(N(U − 1)), so the side-by-side comparison of Req 7.4.5.2 stays fair.
  - **Promotion** (SDD 11.2): unchanged, a version becomes current only if it beats the baseline's
    accuracy. Two additions: a version trained on one user is promoted, since there are no impostor
    claims and nothing for the baseline to tell apart (its FAR, accuracy and baseline metrics are
    stored as NULL); and the refit that adds a newly enrolled user is always promoted, as before.
  - **Refit for a new user** (Req 7.4.6.1) is a full trainer run, so the stored metrics always
    describe the served model. It takes about 1 s for 8 users of 50 strokes; scoring one stroke
    takes about 4 ms, well inside Req 9.1.1's 500 ms.
  - **Not enrolled:** a user under 50 strokes gets 400 `NOT_ENROLLED` without a retrain attempt,
    since a retrain would exclude them anyway (7.4.6.2).
- **Kept from `isolation.py`:** per-user scaling, `contamination = 0.1`, seed 42, the 50-stroke
  minimum. **Changed:** reads MySQL, not Firebase (Req 7.4.1); all 30 features, not 9 (7.4.2);
  held-out evaluation and versioning (7.4.5, 7.4.7); no debug server on `0.0.0.0`.
- **Accepted costs:**
  - `contamination = 0.1` places the boundary so that about 10% of a user's own training strokes
    fall outside it, so FRR on held-out strokes is roughly 10% or more by construction. The K-of-N
    lock (Section 8) tolerates isolated rejects; tune `--contamination` on real data if FRR is too
    high. This is also why the promotion comparison can favour the baseline on easy data.
  - Each user's model ignores other users' strokes, which a discriminative model could exploit.
- **Rejected:** (a) the multi-class RBF SVM of SDD 8.1, for the closed-set problem above.
  (b) Serving both, a classifier plus a one-class check: two models to evaluate and explain, and
  Section 8 says the enhancement uses the one classifier Section 7 serves.
- **Requirement and SDD changes (made):**
  - Requirements Book **Rev 3** (`requirements-book-rev3-marked.pdf`), new text underlined in blue:
    6.3.2 *Match*, the 6.5 example, 7.2.1, 7.3.2, 7.3.3, 7.4.4 and 7.4.6.1. Numbers unchanged.
  - SDD **Revision 2**: 2.3 (the closed-set limitation becomes the fixed false-reject rate), 7.1,
    the Section 8 intro, 8.1 steps 4 and 7 and the formula, the ModelStore paragraph, the 8.2
    classifier and match-rule rows, 11.2 promotion, 11.4 (now the requirement changes as they
    stand) and a new 11.5 revision history.
  - The PDFs have no editable source, so `docs/spec-revisions/apply_d12.py` makes these edits in
    place from the Rev 2 files in git history; re-run it rather than editing the PDFs by hand.
  - Test case specification: TC-ML-02 (accuracy 0.85 in the hand-built example, one model per
    user) and TC-ML-07 (a single enrolled user is served).


### D13. Strokes from another swiper or a locked session are kept but not trained on — Proposed

- **Proposed:** 2026-11-27, after Section 8 (PR #10). Revised 2026-12-01, before merging: a lock
  now excludes the session's verification strokes instead of only the window's. Needs the team's
  agreement.
- **Context:** every stroke is uploaded under the logged-in user. Two kinds may not be that user's:
  (1) in an evaluation session (SDD 9.1) the phone is handed to another person, whose strokes
  carry a different swiper label; (2) in normal use, strokes in a session that locks are likely
  an impostor's. Before this decision both were counted toward enrollment and used by the next
  retrain, so the model learned the impostor as the owner. Evaluation sessions would have
  spoiled the very data recorded to measure FAR.
- **Decision:**
  - **Strokes carry their session.** `StrokeInput` gains optional `sessionTag` (the same tag
    as the session's auth events), `swiperLabel` (evaluation sessions only) and `captureMode`
    (the app's mode at capture). A `PUT` does not change them.
  - **Other swiper.** The first label stored for a user's session is its owner. A stroke whose
    label differs is stored with `excluded_reason = 'other-swiper'`. An unlabelled stroke is the
    owner's: clearing the label ends evaluation. The app uploads in capture order, so the
    owner's first stroke is stored first. Operators set the owner's label first.
  - **Locked session.** When a session locks, the app queues `POST /users/{id}/locks` with the
    session tag, K, N and the time. It goes through the same ordered queue as strokes, so the
    session's strokes are stored before it arrives. The service records a `session_locks` row
    and marks the session's unlabelled verification strokes `locked-session`. Marking only the
    window would miss strokes whose answers were still in flight at the lock, strokes that got no
    result (network, 503), and an impostor's early matches that had already left the window.
    Labelled strokes are not touched, because their swiper is known.
  - **Kept, not deleted.** Excluded strokes stay in MySQL with their reason.
  - **Skipped by the trainer and the count.** `GET /count` and the trainer read only
    `excluded_reason IS NULL`, so the count means "strokes usable for training". Training
    summaries report the two counts in `excludedRows`.
  - **A lock cannot undo enrollment.** The app verifies only once the server's count has reached
    50, and a lock excludes only strokes captured after that, so the count stays at 50 or more and
    re-login returns to verification, as Req 8.4.3.3 requires.
  - **The replay uses the same owner rule** for auth events: an unlabelled result is the
    owner's.
- **Accepted costs and limits:**
  - A false lock also drops the owner's verification strokes from that session.
  - An impostor whose session never locks is still trained on, as are one's strokes during
    enrollment, which is not verified.
  - A model already trained on a session's strokes keeps them until the next trainer run.
- **Rejected:** (a) excluding every mismatched stroke: genuine hard strokes would be dropped,
  so the model would tighten and reject more genuine strokes with each retrain. (b) Not
  uploading other swipers' strokes: loses evaluation data that per-use-case and impostor
  analyses can still use. (c) Deciding locks on the server by replaying auth events: the
  server does not know the K and N the phone was using. (d) Excluding only the window's strokes:
  leaves the gaps above. (e) Training only on enrollment strokes: also closes the never-locked
  case, but leaves 50 strokes per user to train and evaluate on.
- **Requirement changes if accepted:** Req 4.4.3 should read "count of stored strokes usable
  for training"; Req 7.4.2 should add the two exclusions. No PDF revision yet. TC-CA-05 no
  longer expects an unchanged count after re-login.

### D14. Enrollment counts at most an equal share per use case — Accepted

- **Decided:** 2026-12-02 by the team, during the first data-collection session.
- **Context:** enrollment counted any 50 strokes. Users 21 and 22 both enrolled with 50 News
  strokes, made in under a minute. In verification, user 21's first 4 swipe-game strokes were all
  rejected and the session locked: a swipe-game flick is a different gesture from a News scroll,
  and the model had never seen one. Section 2 makes every use case part of normal use, so a user
  who enrolls in one is locked out in the others.
- **Decision:**
  - Each use case counts at most ⌈ENROLL_MIN ÷ U⌉ strokes toward ENROLL_MIN, where U is the number
    of rows in `use_cases`. With news and swipe-game (D15) that is ⌈50 ÷ 2⌉ = 25, so enrollment
    needs 25 strokes in each. (With the original three use cases it was 17.)
  - It is still one threshold (Req 10.3): `GET /count`, the `NOT_ENROLLED` check on
    `/authenticate` and the trainer's eligibility rule all call `enrollment.enrolled_count`.
  - Strokes beyond the cap are stored and trained on; they only stop counting.
  - `GET /count` also returns `perUseCaseMax` and the usable strokes per use case, and the app's
    status strip says when the current use case is full and which one to switch to.
- **Consequences:**
  - Users 21 and 22 drop from 50 to 25 and return to enrollment until they make 25 swipe-game
    strokes. Nothing is deleted.
  - Registering another use case lowers the cap (to 17 for three) and sends every user back to
    enrollment until they use it. That is intended: the model must see every use case.
- **Rejected:** (a) one model per use case: three times the enrollment for the same coverage.
  (b) A separate minimum per use case on top of the 50: a second threshold to keep in step with
  the first. (c) Blocking capture in a full use case: those strokes are still good training data.
- **Requirement changes (made):** Requirements Book **Rev 4** (`requirements-book-rev4-marked.pdf`,
  changes in purple) adds the cap of 25 per use case to 4.4.3, 4.4.3.1, 7.4.3 and 10.3. SDD
  **Revision 3** adds it to 5.1, the count endpoint, 8.1 step 2, Section 10, 11.1 and 11.2. Both are
  made by `docs/spec-revisions/apply_d14_d16.py`.

### D15. The image comparison use case is dropped — Accepted

- **Decided:** 2026-12-02 by the team, during the first data-collection session.
- **Context:** with D14, enrollment needs every use case. The team chose to keep News and the
  swipe game and drop image comparison, so enrollment is 25 strokes in each.
- **Decision:**
  - `ImageComparisonUseCase` and `PatternView` are removed from the app; the selector offers
    News and Swipe game.
  - `image-comparison` is removed from `use_cases` (`db/migrations/002_d15_drop_image_comparison.sql`
    for existing databases). The service then refuses it as an unregistered use case.
  - User 21's 11 image-comparison strokes, made minutes before the decision, were backed up to
    `data/backups/` and deleted with the team's approval.
- **Consequences:** Rev 3's Req 2.4.1 asked for at least two swipe use cases besides the news
  page; one remains. Req 2.4.1.1 (image comparison) is withdrawn and listed under `removed` in
  `docs/test-cases/requirements.yaml`.
- **Requirement changes (made):** Requirements Book **Rev 4** relaxes 2.4.1 to one use case besides
  news, withdraws 2.4.1.1 (the number is kept), and removes image comparison from 1.3.1, 2.1,
  2.3.1, 2.4.4.1, the 2.5 example and 4.1. SDD **Revision 3** changes 3.1 and 3.3. The instructor
  should still be told, since Rev 4 lowers a requirement rather than meeting it.
- **Rejected:** keeping the strokes under a retired-use-case flag: a schema change for 11 strokes.

### D16. Tuned verifier, and promotion decided on unseen strangers — Accepted

- **Decided:** 2026-12-02 by the team, after the first data-collection session (users 22, 23, 24;
  623 training strokes, 12 handoff sessions).
- **Context:** the project verifies a claimed user (one yes-or-no question per swipe: is this
  still the user who logged in?). It does not identify which enrolled user is swiping. On the
  session's data the per-user Isolation Forest (all 30 features, contamination 0.1) accepted 46%
  of other people's strokes, and the lock caught the impostor in 4 of 12 handoffs. The trainer
  kept it as a candidate because the KNN baseline scored higher, but that comparison lets the
  KNN train on every impostor, which is identification. A KNN must name one of the users it
  knows, so it cannot reject a stranger: held out as an unseen person, it accepted 50%.
- **Decision:**
  1. **Features:** the per-user model uses the 11 Phase 1 features plus
     `midStrokeFingerOrientation` (`trainer.MODEL_FEATURES`). Chosen by forward selection from the
     11, by equal error rate against unseen strangers with whole sessions held out. Of the 19
     Phase 2 features only finger orientation gained a point or more (EER 20.2% → 17.6%); all 30
     gave 24.2%. All 30 are still extracted and stored. The selection is the model's first
     pipeline step, so saved models take the full row and older model files still load.
  2. **Contamination 0.2** (was 0.1).
  3. **Promotion:** each user in turn is held out entirely; each remaining user's verifier must
     separate that user's held-out strokes from all the stranger's. The new version becomes
     current if its mean equal error rate is below the baseline's on the same pairs
     (`strangerTest` in the summary). With fewer than 3 users no stranger can be held out, and the
     version is promoted. Accuracy, FAR and FRR are still reported against the baseline
     (Req 7.4.5.2), but no longer decide promotion.
  4. **Lock setting:** the app's default stays 5 of 8 (Req 8.4.3). The evaluation phone runs
     7 of 10, set in the session settings dialog (Req 8.4.4), and the evaluation reports both
     (Req 8.4.5.3).
- **Evidence** (2026-12-02 data, `python -m touchalytics_server.evaluate`):

  | | Before | After |
  |---|---|---|
  | Unseen stranger's strokes accepted | 45% | 5% |
  | Handoffs caught (re-scored, 7 of 10) | 6 of 12 | 12 of 12 |
  | Swipes to catch (median, max) | 6.5, 16 | 6, 11 |
  | Genuine user locked, solo sessions (7 of 10) | 1 per 69 swipes | 1 per 42 swipes |
  | Stranger EER, Phase 2 vs KNN (trainer) | 15.8% vs 25.3% | 9.2% vs 25.3% |

- **Limits:** 3 participants. The features and contamination were chosen on the same data they
  were measured on, so these numbers are optimistic. Confirm with fresh handoffs and the
  remaining participants of fixture F6.
- **Rejected:** (a) only the 11 Phase 1 features: worse than adding finger orientation, and it
  would report that no Phase 2 feature helps, which the data does not show. (b) Manual
  promotion: a person must decide each time. (c) Always promote: nothing stops a worse model.
  (d) Changing the default to 7 of 10: Req 8.4.3 fixes K = 5.
- **Requirement changes:** none. Promotion is an SDD 11.2 rule, not a requirement. Req 7.4.5.2
  and 9.8.1 (report against the baseline) are unchanged.
- **SDD changes (made):** **Revision 3** gives the 20% false-reject rate (2.3, 8.2), the 12 features
  and contamination 0.2 (8, 8.1 step 4), the stranger promotion rule (8.1 step 7, 11.2) and the
  evaluation tool (Section 10), and lists D14–D16 in 11.4.

-- Touchalytics Phase 2 — MySQL 8.4 schema (InnoDB, utf8mb4)
--
-- Design: SDD Section 6. Requirements: Section 5 of the Requirements Book.
-- Load into an empty database:   mysql -u <admin> <database> < db/schema.sql
--
-- Invariants enforced here rather than trusted to the application:
--   * Every stroke and touch point references an existing user and stroke (Req 5.4.3).
--   * A non-legacy stroke has all 30 features (Req 5.4.2.2).
--   * A legacy stroke has the 11 Phase 1 features and NULL for the other 19. Zero-filling
--     the new columns is rejected, which protects training and the baseline (Req 10.6).
--   * A client stroke ID is stored once, which makes uploads idempotent (SDD 5.2).
--   * At most one model version is current (SDD 6.1).
--   * A stroke excluded from training says why (docs/decisions.md D13).
--
-- Feature columns follow FEATURE_ORDER: the property order of FeatureVector in
-- api/openapi.yaml, converted to snake_case. tests/test_contract.py checks this.

SET NAMES utf8mb4;

-- ---------------------------------------------------------------------------
-- users (Req 5.4.2.1)
-- ---------------------------------------------------------------------------
CREATE TABLE users (
    user_id        INT          NOT NULL,
    registered_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'UTC',
    PRIMARY KEY (user_id),
    CONSTRAINT chk_users_positive_id CHECK (user_id > 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- use_cases: lookup table, so a new use case is one INSERT, not a schema change
-- (Req 2.4.2.2, 2.4.4.1)
-- ---------------------------------------------------------------------------
CREATE TABLE use_cases (
    name         VARCHAR(32)   CHARACTER SET ascii NOT NULL,
    description  VARCHAR(255)  NULL,
    PRIMARY KEY (name),
    CONSTRAINT chk_use_cases_name CHECK (REGEXP_LIKE(name, '^[a-z][a-z0-9-]{1,31}$', 'c'))
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

INSERT INTO use_cases (name, description) VALUES
    ('news',             'Reading/browsing WebView (Phase 1 task)'),
    ('image-comparison', 'Swipe between image pairs'),
    ('swipe-game',       'Swipe across moving targets');

-- ---------------------------------------------------------------------------
-- session_locks (D13): one row per lock the app reports. The session's verification
-- strokes point here and are excluded from training and the count.
-- ---------------------------------------------------------------------------
CREATE TABLE session_locks (
    lock_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    client_lock_id  CHAR(36)    CHARACTER SET ascii NOT NULL COMMENT 'UUID from the device; the idempotency key',
    user_id         INT         NOT NULL,
    session_tag     VARCHAR(64) NOT NULL,
    policy_k        TINYINT UNSIGNED NOT NULL,
    policy_n        TINYINT UNSIGNED NOT NULL,
    locked_at       DATETIME(3) NOT NULL COMMENT 'UTC, device clock',
    received_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'UTC, server clock',
    PRIMARY KEY (lock_id),
    UNIQUE KEY uq_session_locks_client_lock_id (client_lock_id),
    KEY idx_session_locks_user (user_id, locked_at),
    CONSTRAINT fk_session_locks_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE,
    CONSTRAINT chk_session_locks_policy CHECK (policy_k >= 1 AND policy_k <= policy_n AND policy_n <= 50)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- strokes (Req 5.4.2.2): one gesture, one column per feature
-- ---------------------------------------------------------------------------
CREATE TABLE strokes (
    stroke_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    client_stroke_id  CHAR(36)    CHARACTER SET ascii NULL COMMENT 'UUID from the device; NULL for legacy rows',
    legacy_key        VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NULL COMMENT 'Firebase push key; NULL for Phase 2 rows',
    user_id           INT         NOT NULL,
    use_case          VARCHAR(32) CHARACTER SET ascii NOT NULL,
    started_at        DATETIME(3) NOT NULL COMMENT 'UTC, device clock',
    ended_at          DATETIME(3) NOT NULL COMMENT 'UTC, device clock',
    received_at       DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'UTC, server clock',
    device_model      VARCHAR(64) NULL,
    is_legacy         BOOLEAN     NOT NULL DEFAULT FALSE,
    session_tag       VARCHAR(64) NULL COMMENT 'Login session the stroke was captured in (D13)',
    swiper_label      VARCHAR(64) NULL COMMENT 'Evaluation sessions only (D13)',
    capture_mode      ENUM('enrollment', 'verification') NULL COMMENT 'The app''s mode at capture (D13)',
    excluded_reason   ENUM('other-swiper', 'locked-session') NULL
                      COMMENT 'Set: kept for the record, not used for training or the count (D13)',
    lock_id           BIGINT UNSIGNED NULL COMMENT 'The lock of the session this stroke was verified in (D13)',

    -- The 30 features, in FEATURE_ORDER (Req 3.4.1.3.1–30). Units: px, ms, px/ms, px/ms², rad.
    start_x                        DOUBLE NULL,  --  1  Phase 1
    start_y                        DOUBLE NULL,  --  2  Phase 1
    stop_x                         DOUBLE NULL,  --  3  Phase 1
    stop_y                         DOUBLE NULL,  --  4  Phase 1
    mid_stroke_pressure            DOUBLE NULL,  --  5  Phase 1
    mid_stroke_area                DOUBLE NULL,  --  6  Phase 1 (legacy rows hold a bounding-box area, px²)
    mid_stroke_finger_orientation  DOUBLE NULL,  --  7
    direction_end_to_end           DOUBLE NULL,  --  8  Phase 1
    average_direction              DOUBLE NULL,  --  9  Phase 1
    average_velocity               DOUBLE NULL,  -- 10  Phase 1
    stroke_duration                DOUBLE NULL,  -- 11  Phase 1
    end_to_end_distance            DOUBLE NULL,  -- 12
    trajectory_length              DOUBLE NULL,  -- 13
    end_to_end_ratio               DOUBLE NULL,  -- 14
    pairwise_velocity_20           DOUBLE NULL,  -- 15
    pairwise_velocity_50           DOUBLE NULL,  -- 16  Phase 1 ("pairwiseVelocityPercentile")
    pairwise_velocity_80           DOUBLE NULL,  -- 17
    pairwise_acceleration_20       DOUBLE NULL,  -- 18
    pairwise_acceleration_50       DOUBLE NULL,  -- 19
    pairwise_acceleration_80       DOUBLE NULL,  -- 20
    median_velocity_last_3         DOUBLE NULL,  -- 21
    median_acceleration_first_5    DOUBLE NULL,  -- 22
    largest_deviation              DOUBLE NULL,  -- 23
    deviation_20                   DOUBLE NULL,  -- 24
    deviation_50                   DOUBLE NULL,  -- 25
    deviation_80                   DOUBLE NULL,  -- 26
    mean_resultant_length          DOUBLE NULL,  -- 27
    inter_stroke_time              DOUBLE NULL,  -- 28
    finger_orientation_change      DOUBLE NULL,  -- 29
    phone_orientation              DOUBLE NULL,  -- 30

    PRIMARY KEY (stroke_id),
    UNIQUE KEY uq_strokes_client_stroke_id (client_stroke_id),
    UNIQUE KEY uq_strokes_legacy_key (legacy_key),
    -- Login count, per-user fetch, trainer per use case (Req 5.4.5)
    KEY idx_strokes_user_legacy_use_case (user_id, is_legacy, use_case),
    KEY idx_strokes_use_case (use_case),
    -- Owner label of a session (D13)
    KEY idx_strokes_session (user_id, session_tag),

    CONSTRAINT fk_strokes_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE,
    CONSTRAINT fk_strokes_use_case FOREIGN KEY (use_case)
        REFERENCES use_cases (name) ON UPDATE CASCADE,
    CONSTRAINT fk_strokes_lock FOREIGN KEY (lock_id)
        REFERENCES session_locks (lock_id) ON DELETE SET NULL,

    CONSTRAINT chk_strokes_times CHECK (ended_at >= started_at),

    -- Phase 2 rows carry a client ID; legacy rows carry their Firebase key instead.
    CONSTRAINT chk_strokes_identity CHECK (
        (is_legacy = FALSE AND client_stroke_id IS NOT NULL AND legacy_key IS NULL)
     OR (is_legacy = TRUE  AND client_stroke_id IS NULL     AND legacy_key IS NOT NULL)
    ),

    -- Non-legacy rows: all 30 features present (Req 5.4.2.2, 7.4.2).
    CONSTRAINT chk_strokes_phase2_complete CHECK (
        is_legacy = TRUE OR (
            start_x IS NOT NULL AND start_y IS NOT NULL AND stop_x IS NOT NULL AND stop_y IS NOT NULL
        AND mid_stroke_pressure IS NOT NULL AND mid_stroke_area IS NOT NULL
        AND mid_stroke_finger_orientation IS NOT NULL
        AND direction_end_to_end IS NOT NULL AND average_direction IS NOT NULL
        AND average_velocity IS NOT NULL AND stroke_duration IS NOT NULL
        AND end_to_end_distance IS NOT NULL AND trajectory_length IS NOT NULL
        AND end_to_end_ratio IS NOT NULL
        AND pairwise_velocity_20 IS NOT NULL AND pairwise_velocity_50 IS NOT NULL
        AND pairwise_velocity_80 IS NOT NULL
        AND pairwise_acceleration_20 IS NOT NULL AND pairwise_acceleration_50 IS NOT NULL
        AND pairwise_acceleration_80 IS NOT NULL
        AND median_velocity_last_3 IS NOT NULL AND median_acceleration_first_5 IS NOT NULL
        AND largest_deviation IS NOT NULL
        AND deviation_20 IS NOT NULL AND deviation_50 IS NOT NULL AND deviation_80 IS NOT NULL
        AND mean_resultant_length IS NOT NULL AND inter_stroke_time IS NOT NULL
        AND finger_orientation_change IS NOT NULL AND phone_orientation IS NOT NULL
        )
    ),

    -- Legacy rows: the 11 Phase 1 values are kept (Req 5.4.6.1)...
    CONSTRAINT chk_strokes_legacy_has_phase1 CHECK (
        is_legacy = FALSE OR (
            start_x IS NOT NULL AND start_y IS NOT NULL AND stop_x IS NOT NULL AND stop_y IS NOT NULL
        AND mid_stroke_pressure IS NOT NULL AND mid_stroke_area IS NOT NULL
        AND direction_end_to_end IS NOT NULL AND average_direction IS NOT NULL
        AND average_velocity IS NOT NULL AND stroke_duration IS NOT NULL
        AND pairwise_velocity_50 IS NOT NULL
        )
    ),

    -- ...and the 19 Phase 2-only features stay NULL, never zero-filled (Req 5.4.6.1, 10.6).
    CONSTRAINT chk_strokes_legacy_new_features_null CHECK (
        is_legacy = FALSE OR (
            mid_stroke_finger_orientation IS NULL
        AND end_to_end_distance IS NULL AND trajectory_length IS NULL AND end_to_end_ratio IS NULL
        AND pairwise_velocity_20 IS NULL AND pairwise_velocity_80 IS NULL
        AND pairwise_acceleration_20 IS NULL AND pairwise_acceleration_50 IS NULL
        AND pairwise_acceleration_80 IS NULL
        AND median_velocity_last_3 IS NULL AND median_acceleration_first_5 IS NULL
        AND largest_deviation IS NULL
        AND deviation_20 IS NULL AND deviation_50 IS NULL AND deviation_80 IS NULL
        AND mean_resultant_length IS NULL AND inter_stroke_time IS NULL
        AND finger_orientation_change IS NULL AND phone_orientation IS NULL
        )
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- touch_points (Req 5.4.2.3): raw samples, so features can be recomputed
-- ---------------------------------------------------------------------------
CREATE TABLE touch_points (
    stroke_id    BIGINT UNSIGNED NOT NULL,
    seq          SMALLINT UNSIGNED NOT NULL COMMENT '0-based capture order',
    x            FLOAT  NOT NULL COMMENT 'px',
    y            FLOAT  NOT NULL COMMENT 'px',
    t            DOUBLE NOT NULL COMMENT 'ms since the first point of the stroke',
    pressure     FLOAT  NOT NULL,
    size         FLOAT  NOT NULL,
    orientation  FLOAT  NOT NULL COMMENT 'radians',
    PRIMARY KEY (stroke_id, seq),
    CONSTRAINT fk_touch_points_stroke FOREIGN KEY (stroke_id)
        REFERENCES strokes (stroke_id) ON DELETE CASCADE,
    CONSTRAINT chk_touch_points_t CHECK (t >= 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- model_versions (Req 5.4.2.4, 7.4.4, 7.4.7)
-- ---------------------------------------------------------------------------
CREATE TABLE model_versions (
    version_id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
    trained_at         DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'UTC',
    status             ENUM('current', 'candidate', 'retired') NOT NULL,
    algorithm          VARCHAR(64)  NOT NULL,
    hyperparameters    JSON         NULL,
    random_seed        INT          NOT NULL,
    enroll_min         INT          NOT NULL,
    user_count         INT UNSIGNED NOT NULL,
    sample_count       INT UNSIGNED NOT NULL,
    test_sample_count  INT UNSIGNED NOT NULL,
    -- accuracy, FAR and every baseline metric are NULL only when one user was trained: there are
    -- no impostor claims and nothing for the baseline to tell apart (docs/decisions.md D12).
    accuracy               DOUBLE NULL,
    false_accept_rate      DOUBLE NULL,
    false_reject_rate      DOUBLE NOT NULL,
    baseline_accuracy          DOUBLE NULL COMMENT 'Phase 1 KNN k=3, 11 features, same split',
    baseline_false_accept_rate DOUBLE NULL,
    baseline_false_reject_rate DOUBLE NULL,
    report             JSON         NOT NULL COMMENT 'Full TrainingSummary: exclusions, per-use-case accuracy',
    model_path         VARCHAR(255) NOT NULL,
    -- 1 for the current version, NULL otherwise. A UNIQUE index allows many NULLs but only one 1.
    current_marker     TINYINT GENERATED ALWAYS AS (IF(status = 'current', 1, NULL)) STORED,
    PRIMARY KEY (version_id),
    UNIQUE KEY uq_model_versions_one_current (current_marker),
    CONSTRAINT chk_model_versions_metrics_present CHECK (
        user_count < 2 OR (
            accuracy IS NOT NULL AND false_accept_rate IS NOT NULL AND baseline_accuracy IS NOT NULL
        AND baseline_false_accept_rate IS NOT NULL AND baseline_false_reject_rate IS NOT NULL
        )
    ),
    CONSTRAINT chk_model_versions_rates CHECK (
            accuracy BETWEEN 0 AND 1 AND false_accept_rate BETWEEN 0 AND 1
        AND false_reject_rate BETWEEN 0 AND 1
        AND baseline_accuracy BETWEEN 0 AND 1 AND baseline_false_accept_rate BETWEEN 0 AND 1
        AND baseline_false_reject_rate BETWEEN 0 AND 1
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- auth_events: every /authenticate result, for the lock-policy replay
-- (SDD 6.1 and 9.1; beyond the 5.4.2 minimum, supports Req 8.4.5)
-- ---------------------------------------------------------------------------
CREATE TABLE auth_events (
    event_id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    claimed_user_id   INT          NOT NULL,
    model_version_id  INT UNSIGNED NOT NULL,
    matched           BOOLEAN      NOT NULL,
    client_stroke_id  CHAR(36)     CHARACTER SET ascii NULL COMMENT 'No FK: the stroke may still be queued on the device',
    session_tag       VARCHAR(64)  NULL,
    client_sequence   BIGINT UNSIGNED NULL,
    swiper_label      VARCHAR(64)  NULL COMMENT 'Evaluation sessions only',
    created_at        DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT 'UTC',
    PRIMARY KEY (event_id),
    KEY idx_auth_events_session (session_tag, client_sequence),
    KEY idx_auth_events_user (claimed_user_id, created_at),
    CONSTRAINT fk_auth_events_user FOREIGN KEY (claimed_user_id)
        REFERENCES users (user_id) ON DELETE CASCADE,
    CONSTRAINT fk_auth_events_model FOREIGN KEY (model_version_id)
        REFERENCES model_versions (version_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci;

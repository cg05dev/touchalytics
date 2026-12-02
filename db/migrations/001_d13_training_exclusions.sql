-- D13 (docs/decisions.md): upgrade a database loaded from db/schema.sql before PR #11.
-- Run once:   mysql -u <admin> <database> < db/migrations/001_d13_training_exclusions.sql
-- A new database needs only db/schema.sql, which already includes this.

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

-- Existing strokes keep NULLs: no session, no label, not excluded.
ALTER TABLE strokes
    ADD COLUMN session_tag     VARCHAR(64) NULL COMMENT 'Login session the stroke was captured in (D13)' AFTER is_legacy,
    ADD COLUMN swiper_label    VARCHAR(64) NULL COMMENT 'Evaluation sessions only (D13)' AFTER session_tag,
    ADD COLUMN capture_mode    ENUM('enrollment', 'verification') NULL COMMENT 'The app''s mode at capture (D13)' AFTER swiper_label,
    ADD COLUMN excluded_reason ENUM('other-swiper', 'locked-session') NULL
                               COMMENT 'Set: kept for the record, not used for training or the count (D13)' AFTER capture_mode,
    ADD COLUMN lock_id         BIGINT UNSIGNED NULL COMMENT 'The lock of the session this stroke was verified in (D13)' AFTER excluded_reason,
    ADD KEY idx_strokes_session (user_id, session_tag),
    ADD CONSTRAINT fk_strokes_lock FOREIGN KEY (lock_id)
        REFERENCES session_locks (lock_id) ON DELETE SET NULL;

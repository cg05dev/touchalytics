"""db/schema.sql against a real MySQL 8.4: each invariant accepts good rows and rejects bad ones.

Every test runs inside a transaction that is rolled back (see the `db` fixture).
"""
from __future__ import annotations

import uuid

import pymysql
import pytest

from contract import FEATURE_COLUMNS, PHASE1_COLUMNS, PHASE2_ONLY_COLUMNS

ER_DUP_ENTRY = 1062
ER_NO_REFERENCED_ROW = 1452
ER_CHECK_CONSTRAINT_VIOLATED = 3819

USER = 12


def full_features(**overrides) -> dict:
    """A complete 30-feature row (values are arbitrary but plausible)."""
    values = {col: float(i + 1) for i, col in enumerate(FEATURE_COLUMNS)}
    values["phone_orientation"] = 0.0
    values.update(overrides)
    return values


def legacy_features(**overrides) -> dict:
    values = {col: float(i + 1) for i, col in enumerate(PHASE1_COLUMNS)}
    values.update(overrides)
    return values


def add_user(db, user_id: int = USER) -> None:
    with db.cursor() as cur:
        cur.execute("INSERT INTO users (user_id) VALUES (%s)", (user_id,))


def insert_stroke(db, *, user_id=USER, use_case="swipe-game", legacy=False,
                  client_id: str | None = "auto", legacy_key: str | None = None,
                  features: dict | None = None, started="2026-11-08 12:00:00.000",
                  ended="2026-11-08 12:00:00.500") -> int:
    if client_id == "auto":
        client_id = None if legacy else str(uuid.uuid4())
    if legacy and legacy_key is None:
        legacy_key = "-P" + uuid.uuid4().hex[:18]
    feats = features if features is not None else (legacy_features() if legacy else full_features())
    cols = ["client_stroke_id", "legacy_key", "user_id", "use_case", "started_at", "ended_at",
            "is_legacy", *feats]
    vals = [client_id, legacy_key, user_id, use_case, started, ended, legacy, *feats.values()]
    sql = f"INSERT INTO strokes ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(vals))})"
    with db.cursor() as cur:
        cur.execute(sql, vals)
        return cur.lastrowid


def add_point(db, stroke_id: int, seq: int, t: float = 0.0) -> None:
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO touch_points (stroke_id, seq, x, y, t, pressure, size, orientation) "
            "VALUES (%s, %s, 10, 20, %s, 0.5, 0.1, 0.0)",
            (stroke_id, seq, t),
        )


def error_code(excinfo) -> int:
    return excinfo.value.args[0]


# --- structure ---------------------------------------------------------------

def test_all_tables_exist(db):
    with db.cursor() as cur:
        cur.execute("SHOW TABLES")
        tables = {row[0] for row in cur.fetchall()}
    assert tables == {"users", "use_cases", "strokes", "touch_points", "model_versions", "auth_events",
                      "session_locks"}


def test_use_cases_are_seeded(db):
    with db.cursor() as cur:
        cur.execute("SELECT name FROM use_cases ORDER BY name")
        assert [r[0] for r in cur.fetchall()] == ["image-comparison", "news", "swipe-game"]


def test_strokes_feature_columns_in_database_follow_feature_order(db):
    with db.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = 'strokes' AND data_type = 'double' "
            "ORDER BY ordinal_position"
        )
        assert [r[0] for r in cur.fetchall()] == FEATURE_COLUMNS


# --- users -------------------------------------------------------------------

@pytest.mark.parametrize("bad_id", [0, -5])
def test_user_id_must_be_positive(db, bad_id):
    with pytest.raises(pymysql.err.OperationalError) as e:
        add_user(db, bad_id)
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


# --- Phase 2 strokes ----------------------------------------------------------

def test_phase2_stroke_and_points_insert(db):
    add_user(db)
    sid = insert_stroke(db)
    for i in range(4):
        add_point(db, sid, i, t=i * 8.0)
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM touch_points WHERE stroke_id = %s", (sid,))
        assert cur.fetchone()[0] == 4


@pytest.mark.parametrize("missing", FEATURE_COLUMNS)
def test_phase2_stroke_missing_any_feature_is_rejected(db, missing):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError) as e:
        insert_stroke(db, features=full_features(**{missing: None}))
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


def test_phase2_stroke_needs_client_id(db):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError) as e:
        insert_stroke(db, client_id=None)
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


def test_duplicate_client_stroke_id_is_rejected(db):
    add_user(db)
    cid = str(uuid.uuid4())
    insert_stroke(db, client_id=cid)
    with pytest.raises(pymysql.err.IntegrityError) as e:
        insert_stroke(db, client_id=cid)
    assert error_code(e) == ER_DUP_ENTRY


def test_end_before_start_is_rejected(db):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError) as e:
        insert_stroke(db, started="2026-11-08 12:00:01", ended="2026-11-08 12:00:00")
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


# --- foreign keys (Req 5.4.3) ---------------------------------------------------

def test_stroke_for_unknown_user_is_rejected(db):
    with pytest.raises(pymysql.err.IntegrityError) as e:
        insert_stroke(db, user_id=999)
    assert error_code(e) == ER_NO_REFERENCED_ROW


def test_stroke_for_unknown_use_case_is_rejected(db):
    add_user(db)
    with pytest.raises(pymysql.err.IntegrityError) as e:
        insert_stroke(db, use_case="not-registered")
    assert error_code(e) == ER_NO_REFERENCED_ROW


def test_touch_point_for_unknown_stroke_is_rejected(db):
    with pytest.raises(pymysql.err.IntegrityError) as e:
        add_point(db, 987654321, 0)
    assert error_code(e) == ER_NO_REFERENCED_ROW


def test_new_use_case_is_one_insert(db):
    add_user(db)
    with db.cursor() as cur:
        cur.execute("INSERT INTO use_cases (name) VALUES ('card-sort')")
    insert_stroke(db, use_case="card-sort")


# --- transactions (Req 5.4.4) -----------------------------------------------------

def test_failed_point_rolls_back_the_whole_stroke(db):
    add_user(db)
    db.commit()  # the user exists outside the stroke transaction
    try:
        cid = str(uuid.uuid4())
        sid = insert_stroke(db, client_id=cid)
        add_point(db, sid, 0)
        with pytest.raises(pymysql.err.OperationalError):
            add_point(db, sid, 1, t=-1.0)  # violates chk_touch_points_t
        db.rollback()  # what the service does on any failure
        with db.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM strokes WHERE client_stroke_id = %s", (cid,))
            assert cur.fetchone()[0] == 0
            cur.execute("SELECT COUNT(*) FROM touch_points WHERE stroke_id = %s", (sid,))
            assert cur.fetchone()[0] == 0
    finally:
        with db.cursor() as cur:
            cur.execute("DELETE FROM users WHERE user_id = %s", (USER,))
        db.commit()


def test_deleting_a_user_removes_their_strokes_and_points(db):
    add_user(db)
    sid = insert_stroke(db)
    add_point(db, sid, 0)
    with db.cursor() as cur:
        cur.execute("DELETE FROM users WHERE user_id = %s", (USER,))
        cur.execute("SELECT COUNT(*) FROM strokes WHERE stroke_id = %s", (sid,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT COUNT(*) FROM touch_points WHERE stroke_id = %s", (sid,))
        assert cur.fetchone()[0] == 0


# --- legacy rows (Req 5.4.6, 10.6) ---------------------------------------------------

def test_legacy_row_with_11_values_and_19_nulls_is_accepted(db):
    add_user(db)
    sid = insert_stroke(db, legacy=True, use_case="news")
    with db.cursor() as cur:
        cur.execute(f"SELECT {', '.join(PHASE2_ONLY_COLUMNS)} FROM strokes WHERE stroke_id = %s", (sid,))
        assert all(v is None for v in cur.fetchone())


@pytest.mark.parametrize("column", PHASE2_ONLY_COLUMNS)
def test_legacy_row_with_zero_filled_new_feature_is_rejected(db, column):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError) as e:
        insert_stroke(db, legacy=True, use_case="news", features=legacy_features(**{column: 0.0}))
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


@pytest.mark.parametrize("column", PHASE1_COLUMNS)
def test_legacy_row_missing_a_phase1_value_is_rejected(db, column):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError) as e:
        insert_stroke(db, legacy=True, use_case="news", features=legacy_features(**{column: None}))
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


def test_legacy_row_needs_legacy_key_and_no_client_id(db):
    add_user(db)
    with pytest.raises(pymysql.err.OperationalError):
        insert_stroke(db, legacy=True, use_case="news", client_id=str(uuid.uuid4()))


def test_migrating_the_same_firebase_record_twice_is_rejected(db):
    add_user(db)
    insert_stroke(db, legacy=True, use_case="news", legacy_key="-P2eAAgZ9SbgebS8wCdr")
    with pytest.raises(pymysql.err.IntegrityError) as e:
        insert_stroke(db, legacy=True, use_case="news", legacy_key="-P2eAAgZ9SbgebS8wCdr")
    assert error_code(e) == ER_DUP_ENTRY


# --- indexes (Req 5.4.5) ---------------------------------------------------------------

def test_login_count_query_uses_the_user_index(db):
    with db.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("EXPLAIN SELECT COUNT(*) FROM strokes WHERE user_id = %s AND is_legacy = FALSE", (USER,))
        plan = cur.fetchone()
    assert plan["key"] == "idx_strokes_user_legacy_use_case"


# --- model versions -----------------------------------------------------------------------

def add_model_version(db, status: str) -> int:
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO model_versions (status, algorithm, random_seed, enroll_min, user_count, "
            "sample_count, test_sample_count, accuracy, false_accept_rate, false_reject_rate, "
            "baseline_accuracy, baseline_false_accept_rate, baseline_false_reject_rate, report, model_path) "
            "VALUES (%s, 'svm-rbf', 42, 50, 3, 150, 30, 0.9, 0.05, 0.1, 0.8, 0.1, 0.2, '{}', 'models/v.joblib')",
            (status,),
        )
        return cur.lastrowid


def test_only_one_model_version_can_be_current(db):
    add_model_version(db, "current")
    add_model_version(db, "candidate")
    add_model_version(db, "candidate")
    with pytest.raises(pymysql.err.IntegrityError) as e:
        add_model_version(db, "current")
    assert error_code(e) == ER_DUP_ENTRY


def test_model_rates_must_be_between_0_and_1(db):
    with db.cursor() as cur, pytest.raises(pymysql.err.OperationalError) as e:
        cur.execute(
            "INSERT INTO model_versions (status, algorithm, random_seed, enroll_min, user_count, "
            "sample_count, test_sample_count, accuracy, false_accept_rate, false_reject_rate, "
            "baseline_accuracy, baseline_false_accept_rate, baseline_false_reject_rate, report, model_path) "
            "VALUES ('candidate', 'svm-rbf', 42, 50, 3, 150, 30, 1.5, 0, 0, 0, 0, 0, '{}', 'x')"
        )
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


def _insert_null_metric_version(db, user_count: int) -> None:
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO model_versions (status, algorithm, random_seed, enroll_min, user_count, "
            "sample_count, test_sample_count, accuracy, false_accept_rate, false_reject_rate, report, model_path) "
            "VALUES ('candidate', 'isolation-forest-per-user', 42, 50, %s, 60, 12, NULL, NULL, 0.1, '{}', 'x')",
            (user_count,),
        )


def test_one_user_version_may_leave_impostor_metrics_null(db):
    """D12: with one user there are no impostor claims and no baseline to compare."""
    _insert_null_metric_version(db, 1)


def test_multi_user_version_needs_every_metric(db):
    with pytest.raises(pymysql.err.OperationalError) as e:
        _insert_null_metric_version(db, 3)
    assert error_code(e) == ER_CHECK_CONSTRAINT_VIOLATED


def test_auth_event_references_user_and_model(db):
    add_user(db)
    vid = add_model_version(db, "current")
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO auth_events (claimed_user_id, model_version_id, matched, session_tag, client_sequence) "
            "VALUES (%s, %s, TRUE, 'session-1', 7)",
            (USER, vid),
        )
        with pytest.raises(pymysql.err.IntegrityError) as e:
            cur.execute(
                "INSERT INTO auth_events (claimed_user_id, model_version_id, matched) VALUES (%s, 999999, FALSE)",
                (USER,),
            )
    assert error_code(e) == ER_NO_REFERENCED_ROW

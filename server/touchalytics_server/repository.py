"""All SQL in the service (SDD 7.1, layer 4).

Every statement is a module-level constant with bound parameters (Req 6.4.3, 9.3.3): no value
from a request is ever formatted into SQL text. The only text built at import time is the list of
feature columns, which comes from features.FEATURE_COLUMNS, a constant. tests/server/
test_sql_safety.py enforces this.

Functions take an open SQLAlchemy Connection; the caller owns the transaction.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .features import FEATURE_COLUMNS, FEATURE_ORDER

EPOCH = datetime(1970, 1, 1)
_COLS = ", ".join(FEATURE_COLUMNS)
_PARAMS = ", ".join(f":{c}" for c in FEATURE_COLUMNS)
_SET = ", ".join(f"{c} = :{c}" for c in FEATURE_COLUMNS)

SELECT_ONE = text("SELECT 1")
SELECT_USER = text("SELECT user_id, registered_at FROM users WHERE user_id = :user_id")
INSERT_USER = text("INSERT INTO users (user_id) VALUES (:user_id)")
USE_CASE_EXISTS = text("SELECT 1 FROM use_cases WHERE name = :name")
# Usable strokes per use case: Phase 2 and not excluded (D13). Served by
# idx_strokes_user_legacy_use_case (Req 5.4.5).
COUNT_USABLE_BY_USE_CASE = text(
    "SELECT use_case, COUNT(*) FROM strokes WHERE user_id = :user_id AND is_legacy = FALSE "
    "AND excluded_reason IS NULL GROUP BY use_case"
)
LIST_USE_CASES = text("SELECT name FROM use_cases ORDER BY name")
SESSION_OWNER_LABEL = text(
    "SELECT swiper_label FROM strokes WHERE user_id = :user_id AND session_tag = :session_tag "
    "AND swiper_label IS NOT NULL ORDER BY stroke_id LIMIT 1"
)
SELECT_BY_CLIENT_ID = text(
    "SELECT stroke_id, user_id FROM strokes WHERE client_stroke_id = :client_stroke_id"
)
SELECT_STROKE_FOR_UPDATE = text(
    "SELECT stroke_id, user_id, client_stroke_id, is_legacy FROM strokes "
    "WHERE stroke_id = :stroke_id FOR UPDATE"
)
INSERT_STROKE = text(
    "INSERT INTO strokes (client_stroke_id, user_id, use_case, started_at, ended_at, device_model, "
    f"is_legacy, session_tag, swiper_label, capture_mode, excluded_reason, {_COLS}) VALUES (:client_stroke_id, "
    ":user_id, :use_case, :started_at, :ended_at, :device_model, FALSE, :session_tag, "
    f":swiper_label, :capture_mode, :excluded_reason, {_PARAMS})"
)
UPDATE_STROKE = text(
    "UPDATE strokes SET use_case = :use_case, started_at = :started_at, ended_at = :ended_at, "
    f"device_model = :device_model, {_SET} WHERE stroke_id = :stroke_id"
)
INSERT_POINT = text(
    "INSERT INTO touch_points (stroke_id, seq, x, y, t, pressure, size, orientation) "
    "VALUES (:stroke_id, :seq, :x, :y, :t, :pressure, :size, :orientation)"
)
DELETE_POINTS = text("DELETE FROM touch_points WHERE stroke_id = :stroke_id")
# Optional filters use the "(:p IS NULL OR col = :p)" form so each query stays one constant.
LIST_STROKES = text(
    "SELECT stroke_id, client_stroke_id, user_id, use_case, started_at, ended_at, device_model, "
    f"is_legacy, excluded_reason, {_COLS} FROM strokes WHERE user_id = :user_id "
    "AND (:use_case IS NULL OR use_case = :use_case) "
    "AND (:include_legacy OR is_legacy = FALSE) "
    "ORDER BY started_at, stroke_id"
)
LIST_POINTS = text(
    "SELECT p.stroke_id, p.x, p.y, p.t, p.pressure, p.size, p.orientation "
    "FROM touch_points p JOIN strokes s ON s.stroke_id = p.stroke_id "
    "WHERE s.user_id = :user_id "
    "AND (:use_case IS NULL OR s.use_case = :use_case) "
    "AND (:include_legacy OR s.is_legacy = FALSE) "
    "ORDER BY p.stroke_id, p.seq"
)
CURRENT_MODEL_VERSION = text("SELECT version_id FROM model_versions WHERE status = 'current'")
SELECT_CURRENT_MODEL = text(
    "SELECT version_id, model_path FROM model_versions WHERE status = 'current'"
)
LIST_USER_IDS = text("SELECT user_id FROM users ORDER BY user_id")
LOAD_TRAINING_ROWS = text(
    f"SELECT stroke_id, user_id, use_case, is_legacy, excluded_reason, {_COLS} FROM strokes "
    "ORDER BY stroke_id"
)
# Offline evaluation (D16): every Phase 2 stroke whose swiper is known, with its session. A
# locked session's strokes are left out, since nobody recorded who made them.
LOAD_EVALUATION_ROWS = text(
    f"SELECT user_id, session_tag, swiper_label, {_COLS} FROM strokes "
    "WHERE is_legacy = FALSE AND session_tag IS NOT NULL "
    "AND (excluded_reason IS NULL OR excluded_reason = 'other-swiper') "
    "ORDER BY started_at, stroke_id"
)
RETIRE_CURRENT_MODEL = text("UPDATE model_versions SET status = 'retired' WHERE status = 'current'")
INSERT_MODEL_VERSION = text(
    "INSERT INTO model_versions (trained_at, status, algorithm, hyperparameters, random_seed, "
    "enroll_min, user_count, sample_count, test_sample_count, accuracy, false_accept_rate, "
    "false_reject_rate, baseline_accuracy, baseline_false_accept_rate, baseline_false_reject_rate, "
    "report, model_path) VALUES (:trained_at, :status, :algorithm, :hyperparameters, :random_seed, "
    ":enroll_min, :user_count, :sample_count, :test_sample_count, :accuracy, :false_accept_rate, "
    ":false_reject_rate, :baseline_accuracy, :baseline_false_accept_rate, "
    ":baseline_false_reject_rate, :report, :model_path)"
)
SELECT_LOCK = text(
    "SELECT lock_id, user_id FROM session_locks WHERE client_lock_id = :client_lock_id"
)
INSERT_LOCK = text(
    "INSERT INTO session_locks (client_lock_id, user_id, session_tag, policy_k, policy_n, locked_at) "
    "VALUES (:client_lock_id, :user_id, :session_tag, :policy_k, :policy_n, :locked_at)"
)
# Enrollment strokes were never checked, so a lock says nothing about them; a labelled stroke's
# swiper is already known. Neither is touched.
MARK_LOCKED_SESSION = text(
    "UPDATE strokes SET lock_id = :lock_id, excluded_reason = 'locked-session' "
    "WHERE user_id = :user_id AND session_tag = :session_tag AND capture_mode = 'verification' "
    "AND swiper_label IS NULL AND excluded_reason IS NULL"
)
SELECT_CURRENT_METRICS = text(
    "SELECT version_id, trained_at, algorithm, user_count, accuracy, false_accept_rate, "
    "false_reject_rate, baseline_accuracy, baseline_false_accept_rate, baseline_false_reject_rate "
    "FROM model_versions WHERE status = 'current'"
)
LIST_AUTH_EVENTS = text(
    "SELECT event_id, claimed_user_id, session_tag, client_sequence, swiper_label, matched "
    "FROM auth_events WHERE session_tag IS NOT NULL "
    "ORDER BY session_tag, client_sequence, event_id"
)
INSERT_AUTH_EVENT = text(
    "INSERT INTO auth_events (claimed_user_id, model_version_id, matched, client_stroke_id, "
    "session_tag, client_sequence, swiper_label) VALUES (:claimed_user_id, :model_version_id, "
    ":matched, :client_stroke_id, :session_tag, :client_sequence, :swiper_label)"
)


# ---------------------------------------------------------------- conversions

def to_datetime(epoch_ms: int) -> datetime:
    """UTC epoch milliseconds -> naive UTC datetime for a DATETIME(3) column."""
    return EPOCH + timedelta(milliseconds=epoch_ms)


def to_epoch_ms(value: datetime) -> int:
    return (value - EPOCH) // timedelta(milliseconds=1)


def _feature_params(features: dict) -> dict:
    return {col: float(features[name]) for name, col in zip(FEATURE_ORDER, FEATURE_COLUMNS)}


# ---------------------------------------------------------------- users

def ping(conn: Connection) -> None:
    conn.execute(SELECT_ONE)


def get_user(conn: Connection, user_id: int) -> Optional[dict]:
    row = conn.execute(SELECT_USER, {"user_id": user_id}).first()
    return None if row is None else {"user_id": row.user_id, "registered_at": row.registered_at}


def insert_user(conn: Connection, user_id: int) -> None:
    conn.execute(INSERT_USER, {"user_id": user_id})


def use_case_exists(conn: Connection, name: str) -> bool:
    return conn.execute(USE_CASE_EXISTS, {"name": name}).first() is not None


def use_case_names(conn: Connection) -> list[str]:
    return [r[0] for r in conn.execute(LIST_USE_CASES)]


def usable_by_use_case(conn: Connection, user_id: int) -> dict[str, int]:
    """Every registered use case with this user's usable stroke count, 0 included."""
    counts = dict(conn.execute(COUNT_USABLE_BY_USE_CASE, {"user_id": user_id}).all())
    return {name: int(counts.get(name, 0)) for name in use_case_names(conn)}


def current_model_version(conn: Connection) -> Optional[int]:
    return conn.execute(CURRENT_MODEL_VERSION).scalar_one_or_none()


# ---------------------------------------------------------------- strokes

def find_by_client_id(conn: Connection, client_stroke_id: str) -> Optional[dict]:
    row = conn.execute(SELECT_BY_CLIENT_ID, {"client_stroke_id": client_stroke_id}).first()
    return None if row is None else {"stroke_id": row.stroke_id, "user_id": row.user_id}


def lock_stroke(conn: Connection, stroke_id: int) -> Optional[dict]:
    row = conn.execute(SELECT_STROKE_FOR_UPDATE, {"stroke_id": stroke_id}).first()
    if row is None:
        return None
    return {"stroke_id": row.stroke_id, "user_id": row.user_id,
            "client_stroke_id": row.client_stroke_id, "is_legacy": bool(row.is_legacy)}


def insert_stroke(conn: Connection, user_id: int, stroke: dict) -> int:
    params = {
        "client_stroke_id": stroke["clientStrokeId"],
        "user_id": user_id,
        "use_case": stroke["useCase"],
        "started_at": to_datetime(stroke["startTime"]),
        "ended_at": to_datetime(stroke["endTime"]),
        "device_model": stroke.get("deviceModel"),
        "session_tag": stroke.get("sessionTag"),
        "swiper_label": stroke.get("swiperLabel"),
        "capture_mode": stroke.get("captureMode"),
        "excluded_reason": stroke.get("excludedReason"),
        **_feature_params(stroke["features"]),
    }
    return int(conn.execute(INSERT_STROKE, params).lastrowid)


def session_owner_label(conn: Connection, user_id: int, session_tag: str) -> Optional[str]:
    """The first swiper label stored for this user's session, in upload order (D13)."""
    return conn.execute(SESSION_OWNER_LABEL,
                        {"user_id": user_id, "session_tag": session_tag}).scalar_one_or_none()


def update_stroke(conn: Connection, stroke_id: int, stroke: dict) -> None:
    conn.execute(UPDATE_STROKE, {
        "stroke_id": stroke_id,
        "use_case": stroke["useCase"],
        "started_at": to_datetime(stroke["startTime"]),
        "ended_at": to_datetime(stroke["endTime"]),
        "device_model": stroke.get("deviceModel"),
        **_feature_params(stroke["features"]),
    })


def insert_points(conn: Connection, stroke_id: int, points: Iterable[dict]) -> None:
    rows = [{"stroke_id": stroke_id, "seq": seq, **p} for seq, p in enumerate(points)]
    conn.execute(INSERT_POINT, rows)  # one executemany; PyMySQL sends it as a multi-row INSERT


def delete_points(conn: Connection, stroke_id: int) -> None:
    conn.execute(DELETE_POINTS, {"stroke_id": stroke_id})


def list_strokes(conn: Connection, user_id: int, use_case: Optional[str], include_legacy: bool) -> list:
    return list(conn.execute(LIST_STROKES, {
        "user_id": user_id, "use_case": use_case, "include_legacy": include_legacy}))


def list_points(conn: Connection, user_id: int, use_case: Optional[str], include_legacy: bool) -> list:
    return list(conn.execute(LIST_POINTS, {
        "user_id": user_id, "use_case": use_case, "include_legacy": include_legacy}))


# ---------------------------------------------------------------- training and models

def list_user_ids(conn: Connection) -> list[int]:
    return [r.user_id for r in conn.execute(LIST_USER_IDS)]


def load_training_rows(conn: Connection) -> list:
    """Every stroke with its 30 feature columns (legacy rows have NULLs), oldest ID first."""
    return list(conn.execute(LOAD_TRAINING_ROWS))


def load_evaluation_rows(conn: Connection) -> list:
    return list(conn.execute(LOAD_EVALUATION_ROWS))


def current_model(conn: Connection) -> Optional[dict]:
    row = conn.execute(SELECT_CURRENT_MODEL).first()
    return None if row is None else {"version_id": row.version_id, "model_path": row.model_path}


def insert_model_version(conn: Connection, version: dict, make_current: bool) -> int:
    """Insert a version row. When it becomes current, the old current row is retired first, in
    the same transaction, so the one-current UNIQUE index never sees two."""
    if make_current:
        conn.execute(RETIRE_CURRENT_MODEL)
    return int(conn.execute(INSERT_MODEL_VERSION,
                            {**version, "status": "current" if make_current else "candidate"}).lastrowid)


def insert_auth_event(conn: Connection, event: dict) -> None:
    conn.execute(INSERT_AUTH_EVENT, event)


# ---------------------------------------------------------------- session locks (D13)

def find_lock(conn: Connection, client_lock_id: str) -> Optional[dict]:
    row = conn.execute(SELECT_LOCK, {"client_lock_id": client_lock_id}).first()
    return None if row is None else dict(row._mapping)


def insert_lock(conn: Connection, user_id: int, report: dict) -> int:
    return int(conn.execute(INSERT_LOCK, {
        "client_lock_id": report["clientLockId"],
        "user_id": user_id,
        "session_tag": report["sessionTag"],
        "policy_k": report["k"],
        "policy_n": report["n"],
        "locked_at": to_datetime(report["lockedAt"]),
    }).lastrowid)


def mark_locked_session(conn: Connection, user_id: int, lock_id: int, session_tag: str) -> int:
    """Exclude the locked session's unlabelled verification strokes; returns how many."""
    return conn.execute(MARK_LOCKED_SESSION, {
        "lock_id": lock_id, "user_id": user_id, "session_tag": session_tag,
    }).rowcount


# ---------------------------------------------------------------- lock-policy replay

def current_metrics(conn: Connection) -> Optional[dict]:
    row = conn.execute(SELECT_CURRENT_METRICS).first()
    return None if row is None else dict(row._mapping)


def list_auth_events(conn: Connection) -> list[dict]:
    """Every logged authentication result that belongs to a session, in session and capture order."""
    return [dict(r._mapping) for r in conn.execute(LIST_AUTH_EVENTS)]

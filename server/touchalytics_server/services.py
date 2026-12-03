"""Business rules (SDD 7.1, layer 3): the enrollment threshold, idempotent inserts, and the
checks that need the database (user exists, use case registered, stroke not legacy).

Each function runs in one transaction from `engine.begin()`. If anything raises, SQLAlchemy rolls
the transaction back, so a stroke and its points are stored together or not at all (Req 5.4.4).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .enrollment import enrolled_count, per_use_case_max
from . import repository as repo
from .errors import Conflict, ModelUnavailable, NotEnrolled, NotFound, ValidationFailed
from .features import FEATURE_COLUMNS, FEATURE_ORDER

ER_DUP_ENTRY = 1062
POINT_FIELDS = ("x", "y", "t", "pressure", "size", "orientation")


def _iso(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _require_user(conn, user_id: int) -> dict:
    user = repo.get_user(conn, user_id)
    if user is None:
        raise NotFound(f"user {user_id} is not registered", field="userId")
    return user


def _require_use_case(conn, name: str, field: str = "useCase") -> None:
    if not repo.use_case_exists(conn, name):
        raise ValidationFailed(f"{field}: '{name}' is not a registered use case", field=field)


def _is_duplicate(exc: IntegrityError, key: str) -> bool:
    args = getattr(exc.orig, "args", ())
    return bool(args) and args[0] == ER_DUP_ENTRY and key in str(args[1] if len(args) > 1 else "")


# ---------------------------------------------------------------- health and users

def health(engine: Engine) -> dict:
    try:
        with engine.connect() as conn:
            repo.ping(conn)
            version = repo.current_model_version(conn)
        return {"status": "ok", "database": "ok", "modelVersion": version}
    except Exception:
        return {"status": "ok", "database": "unavailable", "modelVersion": None}


def register_user(engine: Engine, user_id: int) -> tuple[dict, bool]:
    """Returns (User, created). Idempotent: a second call returns the original registration."""
    try:
        with engine.begin() as conn:
            user = repo.get_user(conn, user_id)
            created = user is None
            if created:
                repo.insert_user(conn, user_id)
                user = repo.get_user(conn, user_id)
    except IntegrityError as exc:
        if not _is_duplicate(exc, "PRIMARY"):
            raise
        with engine.connect() as conn:  # another request registered it first
            user, created = repo.get_user(conn, user_id), False
    return {"userId": user["user_id"], "registeredAt": _iso(user["registered_at"])}, created


def stroke_count(engine: Engine, user_id: int, enroll_min: int) -> dict:
    with engine.connect() as conn:
        _require_user(conn, user_id)
        by_use_case = repo.usable_by_use_case(conn, user_id)
    return {"userId": user_id, "count": enrolled_count(by_use_case, enroll_min), "required": enroll_min,
            "perUseCaseMax": per_use_case_max(enroll_min, len(by_use_case)), "byUseCase": by_use_case}


# ---------------------------------------------------------------- strokes

def insert_stroke(engine: Engine, user_id: int, stroke: dict) -> tuple[dict, bool]:
    """Store a stroke and its points in one transaction. Returns (StrokeCreated, created).

    `clientStrokeId` is the idempotency key (Req 4.4.4.2): re-sending a stored stroke returns its
    existing ID and writes nothing, including when two copies race each other.
    """
    client_id = stroke["clientStrokeId"]
    try:
        with engine.begin() as conn:
            _require_user(conn, user_id)
            existing = repo.find_by_client_id(conn, client_id)
            if existing is not None:
                return _existing(existing, user_id, client_id), False
            _require_use_case(conn, stroke["useCase"])
            stroke = {**stroke, "excludedReason": _exclusion(conn, user_id, stroke)}
            stroke_id = repo.insert_stroke(conn, user_id, stroke)
            repo.insert_points(conn, stroke_id, stroke["points"])
    except IntegrityError as exc:
        if not _is_duplicate(exc, "uq_strokes_client_stroke_id"):
            raise
        with engine.connect() as conn:  # a concurrent retry stored it first
            return _existing(repo.find_by_client_id(conn, client_id), user_id, client_id), False
    return {"strokeId": stroke_id, "clientStrokeId": client_id}, True


def _exclusion(conn, user_id: int, stroke: dict) -> Optional[str]:
    """D13: in an evaluation session the first swiper label stored is the owner's. A stroke
    with any other label is kept for the record but not used for training or the count.
    The app uploads in capture order, so the owner's first stroke is always stored first."""
    label, tag = stroke.get("swiperLabel"), stroke.get("sessionTag")
    if label is None or tag is None:
        return None
    owner = repo.session_owner_label(conn, user_id, tag)
    return "other-swiper" if owner is not None and owner != label else None


def _existing(existing: dict, user_id: int, client_id: str) -> dict:
    if existing["user_id"] != user_id:
        raise ValidationFailed("clientStrokeId: already used by a stroke of another user",
                               field="clientStrokeId")
    return {"strokeId": existing["stroke_id"], "clientStrokeId": client_id}


def update_stroke(engine: Engine, stroke_id: int, stroke: dict) -> dict:
    """Replace a stroke's features, times, use case and points (Req 6.4.1.5)."""
    client_id = stroke["clientStrokeId"]
    with engine.begin() as conn:
        current = repo.lock_stroke(conn, stroke_id)
        if current is None:
            raise NotFound(f"stroke {stroke_id} does not exist", field="strokeId")
        if current["is_legacy"]:
            raise Conflict(f"stroke {stroke_id} is a migrated Phase 1 stroke and cannot be updated "
                           "(it has no raw points to recompute from)")
        if current["client_stroke_id"] != client_id:
            raise Conflict("clientStrokeId: does not match the stored stroke (a PUT cannot move a "
                           "stroke to another key)", field="clientStrokeId")
        _require_use_case(conn, stroke["useCase"])
        repo.update_stroke(conn, stroke_id, stroke)
        repo.delete_points(conn, stroke_id)
        repo.insert_points(conn, stroke_id, stroke["points"])
    return {"strokeId": stroke_id, "clientStrokeId": client_id}


def list_strokes(engine: Engine, user_id: int, use_case: Optional[str], include_legacy: bool,
                 include_points: bool) -> dict:
    with engine.connect() as conn:
        _require_user(conn, user_id)
        if use_case is not None:
            _require_use_case(conn, use_case)
        rows = repo.list_strokes(conn, user_id, use_case, include_legacy)
        points = repo.list_points(conn, user_id, use_case, include_legacy) if include_points else []

    by_stroke: dict[int, list] = {}
    for p in points:
        # Use the mapping, not attributes: Row.t is a SQLAlchemy attribute, not the `t` column.
        m = p._mapping
        by_stroke.setdefault(m["stroke_id"], []).append({k: m[k] for k in POINT_FIELDS})

    strokes = []
    for r in rows:
        m = r._mapping
        features = {name: m[col] for name, col in zip(FEATURE_ORDER, FEATURE_COLUMNS)}
        if features["phoneOrientation"] is not None:
            features["phoneOrientation"] = int(features["phoneOrientation"])
        record = {
            "strokeId": m["stroke_id"],
            "clientStrokeId": m["client_stroke_id"],
            "userId": m["user_id"],
            "useCase": m["use_case"],
            "startTime": repo.to_epoch_ms(m["started_at"]),
            "endTime": repo.to_epoch_ms(m["ended_at"]),
            "deviceModel": m["device_model"],
            "isLegacy": bool(m["is_legacy"]),
            "excludedReason": m["excluded_reason"],
            "features": features,
        }
        if include_points:
            record["points"] = by_stroke.get(m["stroke_id"], [])
        strokes.append(record)
    return {"userId": user_id, "strokes": strokes}


# ---------------------------------------------------------------- session locks (D13)

def report_lock(engine: Engine, user_id: int, report: dict) -> tuple[dict, bool]:
    """Record a lock and exclude its session's verification strokes from training. Returns (LockRecorded, created).

    `clientLockId` is the idempotency key, as `clientStrokeId` is for strokes: a repeat returns
    the original lock and changes nothing.
    """
    client_id = report["clientLockId"]
    try:
        with engine.begin() as conn:
            _require_user(conn, user_id)
            existing = repo.find_lock(conn, client_id)
            if existing is not None:
                return _existing_lock(existing, user_id), False
            lock_id = repo.insert_lock(conn, user_id, report)
            marked = repo.mark_locked_session(conn, user_id, lock_id, report["sessionTag"])
    except IntegrityError as exc:
        if not _is_duplicate(exc, "uq_session_locks_client_lock_id"):
            raise
        with engine.connect() as conn:  # a concurrent retry stored it first
            return _existing_lock(repo.find_lock(conn, client_id), user_id), False
    return {"lockId": lock_id, "excludedStrokes": marked}, True


def _existing_lock(existing: dict, user_id: int) -> dict:
    if existing["user_id"] != user_id:
        raise ValidationFailed("clientLockId: already used by a lock of another user", field="clientLockId")
    return {"lockId": existing["lock_id"], "excludedStrokes": 0}


# ---------------------------------------------------------------- authentication

def authenticate(engine: Engine, user_id: int, request: dict, enroll_min: int, store) -> dict:
    """Does this stroke match the claimed user? (Req 7.4.6, D12)

    The claimed user's model in the current version decides. A user with fewer than ENROLL_MIN
    strokes gets 400 NOT_ENROLLED without a retrain, since a retrain would exclude them anyway
    (7.4.6.2). An enrolled user missing from the model triggers one refit (7.4.6.1). Every result
    is logged as an auth event for the lock-policy replay (SDD 9.1).
    """
    with engine.connect() as conn:
        _require_user(conn, user_id)
        count = enrolled_count(repo.usable_by_use_case(conn, user_id), enroll_min)
        current = repo.current_model(conn)
    if count < enroll_min:
        raise NotEnrolled(f"user {user_id} has {count} of the {enroll_min} strokes needed to verify")

    served = store.served(current)
    if served is None or user_id not in served.models:
        served = store.refit_for(user_id)
    if served is None or user_id not in served.models:
        raise ModelUnavailable(f"no model could be trained for user {user_id}")

    matched = served.accepts(user_id, request["features"])
    with engine.begin() as conn:
        repo.insert_auth_event(conn, {
            "claimed_user_id": user_id, "model_version_id": served.version_id, "matched": matched,
            "client_stroke_id": request.get("clientStrokeId"), "session_tag": request.get("sessionTag"),
            "client_sequence": request.get("clientSequence"), "swiper_label": request.get("swiperLabel"),
        })
    return {"match": matched, "modelVersion": served.version_id}

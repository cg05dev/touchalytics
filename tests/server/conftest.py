"""Fixtures for the web service tests: the Flask app against the throwaway MySQL database.

Requests go through Flask's test client, so everything from routing to SQL is exercised. Each
test starts from empty tables (the use_cases rows from schema.sql stay).
"""
from __future__ import annotations

import copy
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tests"))

from contract import FEATURE_COLUMNS, FEATURE_ORDER, PHASE1_FEATURES, load_openapi  # noqa: E402
from reference_features import (  # noqa: E402
    EXAMPLE_PHONE_ORIENTATION, EXAMPLE_POINTS, EXAMPLE_PREVIOUS_STROKE_END_T, extract,
)

TEST_DATABASE = "touchalytics_test"  # created by the schema_db fixture in tests/conftest.py
TABLES_TO_CLEAR = ("auth_events", "touch_points", "strokes", "session_locks", "users", "model_versions")

# Fixture F2 of the test case specification: the worked example as an upload.
EXAMPLE_FEATURES = extract(EXAMPLE_POINTS, EXAMPLE_PREVIOUS_STROKE_END_T, EXAMPLE_PHONE_ORIENTATION)
EXAMPLE_FEATURES["phoneOrientation"] = int(EXAMPLE_FEATURES["phoneOrientation"])
EXAMPLE_STROKE_POINTS = [
    {"x": 100.0, "y": 200.0, "t": 0.0, "pressure": 0.5, "size": 0.1, "orientation": 0.0},
    {"x": 130.0, "y": 240.0, "t": 10.0, "pressure": 0.6, "size": 0.12, "orientation": 0.1},
    {"x": 190.0, "y": 300.0, "t": 20.0, "pressure": 0.7, "size": 0.14, "orientation": 0.2},
    {"x": 250.0, "y": 400.0, "t": 40.0, "pressure": 0.65, "size": 0.13, "orientation": 0.3},
]
START_TIME = 1_793_030_400_000  # 2026-10-26T16:00:00Z
ADMIN_TOKEN = "test-only-admin-token"
SPEC = load_openapi()


def _connect(params: dict, **kwargs):
    import pymysql

    return pymysql.connect(host=params["host"], port=params["port"], user=params["user"],
                           password=params["password"], charset="utf8mb4", **kwargs)


def make_stroke(**overrides) -> dict:
    """A valid StrokeInput body with a fresh clientStrokeId; override any top-level field."""
    body = {
        "clientStrokeId": str(uuid.uuid4()),
        "useCase": "swipe-game",
        "startTime": START_TIME,
        "endTime": START_TIME + 40,
        "deviceModel": "Pixel 7",
        "features": copy.deepcopy(EXAMPLE_FEATURES),
        "points": copy.deepcopy(EXAMPLE_STROKE_POINTS),
    }
    body.update(overrides)
    return body


@pytest.fixture(scope="session")
def database_url(schema_db) -> str:
    p = schema_db
    return f"mysql+pymysql://{p['user']}:{p['password']}@{p['host']}:{p['port']}/{TEST_DATABASE}"


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("models")


@pytest.fixture(scope="session")
def app(database_url, model_dir):
    from touchalytics_server import create_app

    application = create_app({"DATABASE_URL": database_url, "TESTING": True,
                              "MODEL_DIR": str(model_dir), "ADMIN_TOKEN": ADMIN_TOKEN})
    yield application
    application.extensions["touchalytics.engine"].dispose()


@pytest.fixture
def engine(app):
    return app.extensions["touchalytics.engine"]


@pytest.fixture
def client(app, sql):
    return app.test_client()


@pytest.fixture
def sql(schema_db):
    """An autocommit connection for arranging and checking rows directly. Tables are emptied
    after each test."""
    conn = _connect(schema_db, database=TEST_DATABASE, autocommit=True)
    try:
        yield conn
    finally:
        with conn.cursor() as cur:
            for table in TABLES_TO_CLEAR:
                cur.execute(f"DELETE FROM {table}")  # table names are constants above
        conn.close()


# ---------------------------------------------------------------- contract checks

def _resolve(node: dict) -> dict:
    while "$ref" in node and node["$ref"].startswith("#/components/responses/"):
        node = SPEC["components"]["responses"][node["$ref"].rsplit("/", 1)[1]]
    return node


def conforms(response, path: str, method: str):
    """Assert the response matches the schema api/openapi.yaml declares for its status; return the body."""
    from jsonschema import Draft202012Validator

    responses = SPEC["paths"][path][method]["responses"]
    status = str(response.status_code)
    assert status in responses, f"{method.upper()} {path} returned undeclared status {status}"
    schema = _resolve(responses[status])["content"]["application/json"]["schema"]
    body = response.get_json()
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(body)
    return body


def assert_error(response, path, method, status, code, field=None):
    assert response.status_code == status, response.get_json()
    body = conforms(response, path, method)
    assert body["error"] == code
    if field is not None:
        assert body.get("field") == field
    return body


# ---------------------------------------------------------------- synthetic feature data

NON_NEGATIVE = [FEATURE_ORDER.index(n) for n in (
    "strokeDuration", "endToEndDistance", "trajectoryLength", "largestDeviation", "deviation20",
    "deviation50", "deviation80", "interStrokeTime")]
MRL = FEATURE_ORDER.index("meanResultantLength")
PHONE = FEATURE_ORDER.index("phoneOrientation")
PHASE1_INDEX = [FEATURE_ORDER.index(n) for n in PHASE1_FEATURES]


def user_centers(rng, user_ids, shared_phase1: bool = False) -> dict[int, np.ndarray]:
    """A distinct swipe style per user. With shared_phase1, users differ only outside the 11
    Phase 1 features, so the baseline cannot tell them apart."""
    shared = rng.normal(0, 3, len(FEATURE_ORDER))
    centers = {}
    for uid in user_ids:
        c = rng.normal(0, 3, len(FEATURE_ORDER))
        if shared_phase1:
            c[PHASE1_INDEX] = shared[PHASE1_INDEX]
        centers[uid] = c
    return centers


def _constrain(X: np.ndarray) -> np.ndarray:
    """Map raw values onto the contract's ranges (non-negative, 0..1, orientation 0)."""
    X = X.copy()
    X[:, NON_NEGATIVE] = np.abs(X[:, NON_NEGATIVE])
    X[:, MRL] = 1 / (1 + np.exp(-X[:, MRL]))
    X[:, PHONE] = 0
    return X


def synthetic_features(rng, center: np.ndarray, n: int, spread: float = 0.3) -> np.ndarray:
    return _constrain(center + rng.normal(0, spread, (n, len(FEATURE_ORDER))))


def typical_stroke(center: np.ndarray) -> np.ndarray:
    """The noise-free stroke of a user's style: a valid request, inside that user's cluster."""
    return _constrain(center[None, :])[0]


USE_CASES = ("news", "swipe-game")  # image-comparison dropped (D15)


def add_feature_strokes(conn, user_id: int, X: np.ndarray) -> None:
    """Insert Phase 2 strokes (features only, no points) straight into MySQL, cycling use cases."""
    cols = ", ".join(FEATURE_COLUMNS)
    marks = ", ".join(["%s"] * len(FEATURE_COLUMNS))
    base = datetime(2026, 11, 1)
    rows = [(str(uuid.uuid4()), user_id, USE_CASES[i % len(USE_CASES)], base + timedelta(seconds=i),
             base + timedelta(seconds=i, milliseconds=200), *map(float, x)) for i, x in enumerate(X)]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO strokes (client_stroke_id, user_id, use_case, started_at, ended_at, is_legacy, "
            f"{cols}) VALUES (%s, %s, %s, %s, %s, FALSE, {marks})", rows)


def enroll_synthetic(conn, centers: dict[int, np.ndarray], n: int, rng) -> None:
    for uid, center in centers.items():
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO users (user_id) VALUES (%s)", (uid,))
        add_feature_strokes(conn, uid, synthetic_features(rng, center, n))


def feature_dict(x: np.ndarray) -> dict:
    d = {name: float(v) for name, v in zip(FEATURE_ORDER, x)}
    d["phoneOrientation"] = int(d["phoneOrientation"])
    return d


def query(conn, statement: str, params: tuple = ()) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(statement, params)
        return list(cur.fetchall())


def count_rows(conn, table: str) -> int:
    return query(conn, f"SELECT COUNT(*) FROM {table}")[0][0]


def table_counts(conn) -> dict[str, int]:
    return {t: count_rows(conn, t) for t in ("users", "strokes", "touch_points", "auth_events", "use_cases")}


def register(client, user_id: int) -> None:
    assert client.post("/users", json={"userId": user_id}).status_code in (200, 201)


def add_strokes(client, user_id: int, n: int, use_case: str | None = None) -> list[int]:
    """n strokes in one use case, or alternating between them when none is given (so n = 50
    enrolls the user under D14's per-use-case cap)."""
    ids = []
    for i in range(n):
        r = client.post(f"/users/{user_id}/strokes",
                        json=make_stroke(useCase=use_case or USE_CASES[i % len(USE_CASES)], startTime=START_TIME + 1000 * i,
                                         endTime=START_TIME + 1000 * i + 40))
        assert r.status_code == 201, r.get_json()
        ids.append(r.get_json()["strokeId"])
    return ids


def add_legacy_stroke(conn, user_id: int, key: str) -> int:
    """A migrated Phase 1 row: 11 features, the other 19 NULL, no points (Req 5.4.6.1)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO strokes (legacy_key, user_id, use_case, started_at, ended_at, is_legacy, "
            "start_x, start_y, stop_x, stop_y, mid_stroke_pressure, mid_stroke_area, direction_end_to_end, "
            "average_direction, average_velocity, stroke_duration, pairwise_velocity_50) "
            "VALUES (%s, %s, 'news', '2026-09-28 12:00:00.000', '2026-09-28 12:00:00.200', TRUE, "
            "1, 2, 3, 4, 1, 900, 0.5, 0.4, 2.5, 200, 2.4)",
            (key, user_id),
        )
        return cur.lastrowid

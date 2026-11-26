"""Fixtures for the web service tests: the Flask app against the throwaway MySQL database.

Requests go through Flask's test client, so everything from routing to SQL is exercised. Each
test starts from empty tables (the use_cases rows from schema.sql stay).
"""
from __future__ import annotations

import copy
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tests"))

from reference_features import (  # noqa: E402
    EXAMPLE_PHONE_ORIENTATION, EXAMPLE_POINTS, EXAMPLE_PREVIOUS_STROKE_END_T, extract,
)

TEST_DATABASE = "touchalytics_test"  # created by the schema_db fixture in tests/conftest.py
TABLES_TO_CLEAR = ("auth_events", "touch_points", "strokes", "users", "model_versions")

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
def app(database_url):
    from touchalytics_server import create_app

    application = create_app({"DATABASE_URL": database_url, "TESTING": True})
    yield application
    application.extensions["touchalytics.engine"].dispose()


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


def add_strokes(client, user_id: int, n: int, use_case: str = "news") -> list[int]:
    ids = []
    for i in range(n):
        r = client.post(f"/users/{user_id}/strokes",
                        json=make_stroke(useCase=use_case, startTime=START_TIME + 1000 * i,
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

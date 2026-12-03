"""The offline evaluation tool (docs/decisions.md D16) on synthetic sessions with known swipers."""
import uuid
from datetime import datetime, timedelta

import numpy as np
import pytest

from conftest import synthetic_features, user_centers
from touchalytics_server import evaluate
from touchalytics_server.features import FEATURE_COLUMNS

START = datetime(2026, 11, 1)


def insert_session(sql, account, swipers, rng, centers, clock):
    """One session on `account`'s login: a list of (person, label, count) stretches."""
    tag = str(uuid.uuid4())
    cols = ", ".join(FEATURE_COLUMNS)
    marks = ", ".join(["%s"] * len(FEATURE_COLUMNS))
    rows = []
    for person, label, n in swipers:
        for x in synthetic_features(rng, centers[person], n):
            clock[0] += 1
            at = START + timedelta(seconds=clock[0])
            rows.append((str(uuid.uuid4()), account, "news", at, at + timedelta(milliseconds=200), tag, label,
                         *map(float, x)))
    with sql.cursor() as cur:
        cur.executemany("INSERT INTO strokes (client_stroke_id, user_id, use_case, started_at, ended_at, "
                        f"is_legacy, session_tag, swiper_label, {cols}) "
                        f"VALUES (%s, %s, %s, %s, %s, FALSE, %s, %s, {marks})", rows)
    return tag


@pytest.fixture
def data(sql, engine):
    rng = np.random.default_rng(3)
    centers = user_centers(rng, [1, 2, 3])
    clock = [0]
    with sql.cursor() as cur:
        cur.executemany("INSERT INTO users (user_id) VALUES (%s)", [(1,), (2,), (3,)])
    for _ in range(4):
        for u in (1, 2, 3):
            insert_session(sql, u, [(u, None, 20)], rng, centers, clock)  # solo, unlabelled
    insert_session(sql, 1, [(1, "1", 10), (2, "2", 15)], rng, centers, clock)  # handoff 1 -> 2
    insert_session(sql, 2, [(2, "2", 10), (3, "3", 15)], rng, centers, clock)  # handoff 2 -> 3
    return evaluate.load(engine)


def test_load_names_who_swiped_each_stroke(data):
    assert len(data.X) == 4 * 3 * 20 + 2 * 25
    handoff = data.session == data.session[data.label == "3"][0]
    assert data.account[handoff].tolist() == [2] * 25
    assert data.person[handoff].tolist() == [2] * 10 + [3] * 15


def test_a_label_that_is_not_a_user_id_is_its_own_person(sql, engine):
    rng = np.random.default_rng(4)
    centers = user_centers(rng, [1, 2])
    sql.cursor().execute("INSERT INTO users (user_id) VALUES (1)")
    insert_session(sql, 1, [(1, "1", 3), (2, "amy", 3)], rng, centers, [0])
    d = evaluate.load(engine)
    assert d.person.tolist() == [1, 1, 1, -1, -1, -1]


def test_the_tuned_forest_rejects_strangers_the_knn_cannot(data):
    forest = evaluate.stranger(data, evaluate.isolation_forest())
    knn = evaluate.stranger(data, evaluate.knn())
    assert forest < 0.1 and knn > 0.3  # the KNN must name one of the users it knows
    far, frr = evaluate.sessions(data, evaluate.isolation_forest())
    assert far < 0.1 and frr < 0.5


def test_handoffs_are_rescored_and_replayed(data):
    result = evaluate.handoffs(data, evaluate.isolation_forest(), policies=((5, 8),))
    assert result["handoffSessions"] == 2
    o = result["byPolicy"][(5, 8)]
    assert len(o["detections"]) == 2 and o["never"] == 0
    assert all(1 <= d <= 15 for d in o["detections"])  # the owner's own misses can still be in the window


def test_solo_sessions_count_genuine_swipes(data):
    locks, swipes = evaluate.solo(data, evaluate.isolation_forest(), policies=((7, 10),))[(7, 10)]
    assert swipes == 4 * 3 * 20 and locks <= 6


def test_stranger_eer_separates_distinct_styles(data):
    assert evaluate.stranger_eer(data, evaluate.MODEL_FEATURES, trees=50) < 0.1

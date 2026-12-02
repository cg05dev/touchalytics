"""D14: each use case counts at most ceil(ENROLL_MIN / U) strokes toward enrollment, everywhere."""
import numpy as np
import pytest

from conftest import (
    EXAMPLE_FEATURES, add_feature_strokes, add_strokes, assert_error, enroll_synthetic, register,
    synthetic_features, user_centers,
)
from touchalytics_server import trainer
from touchalytics_server.enrollment import enrolled_count, per_use_case_max


@pytest.mark.parametrize("enroll_min, use_cases, cap", [(50, 2, 25), (50, 3, 17), (10, 2, 5), (51, 2, 26), (50, 1, 50)])
def test_the_cap_is_the_threshold_shared_out(enroll_min, use_cases, cap):
    assert per_use_case_max(enroll_min, use_cases) == cap


@pytest.mark.parametrize("counts, expected", [
    ((50, 0), 25), ((25, 25), 50), ((30, 11), 36), ((25, 24), 49), ((0, 0), 0), ((99, 99), 50),
])
def test_only_the_capped_strokes_count(counts, expected):
    assert enrolled_count(dict(zip("ab", counts)), 50) == expected


def test_the_cap_follows_the_registered_use_cases(client, sql):
    register(client, 12)
    assert client.get("/users/12/count").get_json()["perUseCaseMax"] == 25
    sql.cursor().execute("INSERT INTO use_cases (name) VALUES ('maze')")
    try:
        body = client.get("/users/12/count").get_json()
        assert (body["perUseCaseMax"], sorted(body["byUseCase"])) == (17, ["maze", "news", "swipe-game"])
    finally:  # the per-test reset keeps use_cases, so later tests would see three use cases
        sql.cursor().execute("DELETE FROM use_cases WHERE name = 'maze'")


def test_one_use_case_never_enrolls(client):
    register(client, 12)
    add_strokes(client, 12, 60, "news")
    body = client.get("/users/12/count").get_json()
    assert (body["count"], body["byUseCase"]) == (25, {"news": 60, "swipe-game": 0})
    r = client.post("/authenticate/12", json={"features": EXAMPLE_FEATURES})
    body = assert_error(r, "/authenticate/{userId}", "post", 400, "NOT_ENROLLED")
    assert "25 of the 50" in body["message"]


def test_25_and_25_enrolls_and_authenticates(client):
    register(client, 12)
    for use_case in ("news", "swipe-game"):
        add_strokes(client, 12, 25, use_case)
    assert client.get("/users/12/count").get_json()["count"] == 50
    assert client.post("/authenticate/12", json={"features": EXAMPLE_FEATURES}).status_code == 200


def test_the_trainer_uses_the_same_rule_and_trains_on_every_stroke(engine, sql):
    rng = np.random.default_rng(1)
    centers = user_centers(rng, [1, 2])
    enroll_synthetic(sql, {1: centers[1]}, 60, rng)                       # 30 per use case: enrolled
    sql.cursor().execute("INSERT INTO users (user_id) VALUES (2)")
    add_feature_strokes(sql, 2, synthetic_features(rng, centers[2], 60))
    sql.cursor().execute("UPDATE strokes SET use_case = 'news' WHERE user_id = 2")  # 60 news: 25
    ds = trainer.load_dataset(engine, 50)
    assert set(ds.user_ids.tolist()) == {1} and len(ds.user_ids) == 60
    assert ds.excluded_users == [{"userId": 2, "reason": "too_few_strokes", "strokeCount": 25}]

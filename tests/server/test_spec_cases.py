"""Test cases run with exactly the inputs the test case specification gives (fixtures F2, F3 and F7).

The other files here test the same behaviour more broadly, often with smaller or different inputs;
this one closes the gaps between them and docs/test-cases/test-cases.yaml. Each test names its case.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from urllib.parse import quote

import numpy as np
import pytest
from sklearn.ensemble import IsolationForest
from sqlalchemy import event

from conftest import (
    ADMIN_TOKEN, EXAMPLE_FEATURES, PHASE1_INDEX, add_feature_strokes, add_legacy_stroke, add_strokes,
    assert_error, conforms, count_rows, enroll_synthetic, feature_dict, make_stroke, query, register,
    synthetic_features, typical_stroke, user_centers,
)
from touchalytics_server import create_app, model_store, trainer
from touchalytics_server.features import FEATURE_ORDER

CONFIG = trainer.TrainerConfig()


def all_counts(sql) -> dict[str, int]:
    return {t: count_rows(sql, t) for (t,) in query(sql, "SHOW TABLES")}


@pytest.fixture
def statements(engine):
    """The SQL the service sends while the test runs."""
    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    yield seen
    event.remove(engine, "before_cursor_execute", record)


@pytest.fixture
def fits(monkeypatch):
    """Every IsolationForest.fit call."""
    calls = []
    real = IsolationForest.fit
    monkeypatch.setattr(IsolationForest, "fit", lambda self, *a, **k: calls.append(1) or real(self, *a, **k))
    return calls


def load_f3(sql, shared_phase1: bool = False) -> dict:
    """Fixture F3, seed 42. Returns each user's centre."""
    rng = np.random.default_rng(42)
    centers = user_centers(rng, [*range(1, 11), 40, 42], shared_phase1=shared_phase1)
    enroll_synthetic(sql, {u: centers[u] for u in range(1, 11)}, 60, rng)
    enroll_synthetic(sql, {40: centers[40]}, 40, rng)
    for uid in (41, 42):
        sql.cursor().execute("INSERT INTO users (user_id) VALUES (%s)", (uid,))
        for i in range(50):
            add_legacy_stroke(sql, uid, f"phase1/{uid}/{i}")
    add_feature_strokes(sql, 42, synthetic_features(rng, centers[42], 55))
    return centers


# ---------------------------------------------------------------- TC-API-01

@pytest.mark.parametrize("raw, field", [
    ('{"userId": 0}', "userId"), ('{"userId": -1}', "userId"), ('{"userId": "12"}', "userId"),
    ('{"userId": 1.5}', "userId"), ('{"userId": 2147483648}', "userId"), ("{}", "userId"),
    ('{"userId": 12, "extra": 1}', "extra"), ("not json", "body"),
])
def test_api_01_invalid_registrations_change_nothing(client, sql, raw, field):
    r = client.post("/users", data=raw, content_type="application/json")
    assert_error(r, "/users", "post", 400, "VALIDATION_ERROR", field)
    assert count_rows(sql, "users") == 0


# ---------------------------------------------------------------- TC-API-02

def test_api_02_a_stroke_is_stored_once(client, sql):
    register(client, 12)
    f2 = make_stroke()
    first = client.post("/users/12/strokes", json=f2)
    assert first.status_code == 201 and first.get_json()["clientStrokeId"] == f2["clientStrokeId"]
    for status, response in [(201, first), (200, client.post("/users/12/strokes", json=f2))]:
        assert response.status_code == status and response.get_json() == first.get_json()
        assert (count_rows(sql, "strokes"), count_rows(sql, "touch_points")) == (1, 4)
    r = client.post("/users/999/strokes", json=make_stroke())
    assert_error(r, "/users/{userId}/strokes", "post", 404, "NOT_FOUND")
    assert (count_rows(sql, "strokes"), count_rows(sql, "touch_points")) == (1, 4)


# ---------------------------------------------------------------- TC-API-03

F2_WITHOUT_PHONE = {k: v for k, v in EXAMPLE_FEATURES.items() if k != "phoneOrientation"}


@pytest.mark.parametrize("change, field", [
    ({"features": F2_WITHOUT_PHONE}, "features.phoneOrientation"),
    ({"features": {**EXAMPLE_FEATURES, "startX": "abc"}}, "features.startX"),
    ({"features": {**EXAMPLE_FEATURES, "startX": "NaN"}}, "features.startX"),
    ({"features": {**EXAMPLE_FEATURES, "pressure2": 0.5}}, "features.pressure2"),
    ({"points": make_stroke()["points"][:3]}, "points"),
    ({"endTime": make_stroke()["startTime"] - 1}, "endTime"),
    ({"features": [0.0] * 30}, "features"),
    ({"clientStrokeId": "not-a-uuid"}, "clientStrokeId"),
])
def test_api_03_invalid_payloads_issue_no_sql(client, sql, statements, change, field):
    """Every variant except (e): validation runs before any SQL."""
    register(client, 12)
    before = all_counts(sql)
    statements.clear()
    r = client.post("/users/12/strokes", json=make_stroke(**change))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", field)
    assert statements == []
    assert all_counts(sql) == before


def test_api_03e_an_unregistered_use_case_only_reads(client, sql, statements):
    """A well-formed name can only be checked against use_cases, so this variant does read."""
    register(client, 12)
    before = all_counts(sql)
    statements.clear()
    r = client.post("/users/12/strokes", json=make_stroke(useCase="chess"))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", "useCase")
    assert statements and all(s.lstrip().upper().startswith("SELECT") for s in statements), statements
    assert all_counts(sql) == before


# ---------------------------------------------------------------- TC-API-04

def test_api_04_listing(client, sql):
    path = "/users/{userId}/strokes"
    register(client, 12)
    register(client, 13)
    news = add_strokes(client, 12, 3, "news")
    game = add_strokes(client, 12, 2, "swipe-game")
    for key in ("a", "b"):
        add_legacy_stroke(sql, 12, key)
    add_strokes(client, 13, 5)

    def listed(params=""):
        return conforms(client.get(f"/users/12/strokes{params}"), path, "get")["strokes"]

    plain = listed()
    assert {s["strokeId"] for s in plain} == {*news, *game} and len(plain) == 5
    assert {s["userId"] for s in plain} == {12} and all("points" not in s for s in plain)
    assert [s["startTime"] for s in plain] == sorted(s["startTime"] for s in plain)

    assert [s["strokeId"] for s in listed("?useCase=swipe-game")] == game

    everything = listed("?includeLegacy=true")
    legacy = [s for s in everything if s["isLegacy"]]
    assert len(everything) == 7 and len(legacy) == 2
    assert all(sum(v is None for v in s["features"].values()) == 19 for s in legacy)

    with_points = listed("?includePoints=true")
    assert len(with_points) == 5
    for s in with_points:
        assert [p["t"] for p in s["points"]] == [0, 10, 20, 40]  # seq order

    assert_error(client.get("/users/12/strokes?useCase=chess"), path, "get", 400, "VALIDATION_ERROR", "useCase")
    assert_error(client.get("/users/999/strokes"), path, "get", 404, "NOT_FOUND")


def test_api_04_points_follow_seq_not_insertion_order(client, sql):
    register(client, 12)
    sid = add_strokes(client, 12, 1)[0]
    with sql.cursor() as cur:  # rewrite the rows last point first
        cur.execute("SELECT seq, x, y, t, pressure, size, orientation FROM touch_points WHERE stroke_id = %s", (sid,))
        rows = sorted(cur.fetchall(), reverse=True)
        cur.execute("DELETE FROM touch_points WHERE stroke_id = %s", (sid,))
        for row in rows:
            cur.execute("INSERT INTO touch_points (stroke_id, seq, x, y, t, pressure, size, orientation) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", (sid, *row))
    (s,) = client.get("/users/12/strokes?includePoints=true").get_json()["strokes"]
    assert [p["t"] for p in s["points"]] == [0, 10, 20, 40]


# ---------------------------------------------------------------- TC-API-05

def test_api_05_count(client, sql):
    path = "/users/{userId}/count"
    register(client, 12)
    register(client, 77)
    for use_case, n in (("news", 25), ("swipe-game", 22)):
        add_strokes(client, 12, n, use_case)
    for i in range(30):
        add_legacy_stroke(sql, 12, f"k{i}")
    counts = {"news": 25, "swipe-game": 22}
    assert conforms(client.get("/users/12/count"), path, "get") == {
        "userId": 12, "count": 47, "required": 50, "perUseCaseMax": 25, "byUseCase": counts}
    assert conforms(client.get("/users/77/count"), path, "get")["count"] == 0
    assert_error(client.get("/users/999/count"), path, "get", 404, "NOT_FOUND")

    add_strokes(client, 12, 5, "news")  # D14: news already counts its 25
    body = client.get("/users/12/count").get_json()
    assert (body["count"], body["byUseCase"]["news"]) == (47, 30)


# ---------------------------------------------------------------- TC-API-07

def test_api_07_authenticate(client, engine, sql, model_dir):
    path = "/authenticate/{userId}"
    centers = load_f3(sql)
    trainer.train(engine, model_dir, CONFIG, always_promote=True)
    held_out = {"features": feature_dict(typical_stroke(centers[3]))}  # user 3's style; not in the data

    for claimed, expected in [(3, True), (4, False)]:
        r = client.post(f"/authenticate/{claimed}", json=held_out)
        assert r.status_code == 200
        body = conforms(r, path, "post")
        assert set(body) == {"match", "modelVersion"} and body["match"] is expected
    assert count_rows(sql, "auth_events") == 2

    assert_error(client.post("/authenticate/40", json=held_out), path, "post", 400, "NOT_ENROLLED")
    assert_error(client.post("/authenticate/999", json=held_out), path, "post", 404, "NOT_FOUND")
    assert_error(client.post("/authenticate/3", json={"features": F2_WITHOUT_PHONE}), path, "post", 400,
                 "VALIDATION_ERROR", "features.phoneOrientation")
    assert count_rows(sql, "auth_events") == 2


# ---------------------------------------------------------------- TC-API-09

F7 = ["12 OR 1=1", "12;DROP TABLE strokes", "1); DELETE FROM users; --", "news' OR '1'='1", "1 UNION SELECT 1"]


@pytest.mark.parametrize("raw", F7)
def test_api_09_injection_fails_closed(client, sql, raw):
    register(client, 12)
    add_strokes(client, 12, 2)
    before = all_counts(sql)
    p = quote(raw)
    feature = {**EXAMPLE_FEATURES, "startX": raw}
    responses = [
        client.get(f"/users/{p}/count"), client.get(f"/users/{p}/strokes"),
        client.post(f"/users/{p}/strokes", json=make_stroke()), client.post(f"/users/{p}/locks", json={}),
        client.put(f"/strokes/{p}", json=make_stroke()),
        client.post(f"/authenticate/{p}", json={"features": EXAMPLE_FEATURES}),
        client.post("/users/12/strokes", json=make_stroke(features=feature)),
        client.post("/authenticate/12", json={"features": feature}),
        client.post("/users/12/strokes", json=make_stroke(useCase=raw)),
        client.get("/users/12/strokes", query_string={"useCase": raw}),
        client.post("/users", json={"userId": raw}),
    ]
    assert [r.status_code for r in responses] == [400] * len(responses)
    assert all_counts(sql) == before


# ---------------------------------------------------------------- TC-ML-01

def test_ml_01_the_cli_trains_only_on_eligible_phase2_rows(database_url, engine, sql, tmp_path, monkeypatch, capsys):
    load_f3(sql)
    monkeypatch.setenv("DATABASE_URL", database_url)
    matrix = []
    real = trainer.load_dataset
    monkeypatch.setattr(trainer, "load_dataset", lambda *a: matrix.append(real(*a)) or matrix[-1])
    assert trainer.main(["--model-dir", str(tmp_path)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert (summary["userCount"], summary["sampleCount"]) == (11, 655)
    assert summary["excludedUsers"] == [
        {"userId": 40, "reason": "too_few_strokes", "strokeCount": 40},
        {"userId": 41, "reason": "legacy_only", "strokeCount": 0}]
    assert summary["excludedRows"]["legacy"] == 100
    (ds,) = matrix
    assert set(ds.user_ids.tolist()) == {*range(1, 11), 42}
    legacy = {r[0] for r in query(sql, "SELECT stroke_id FROM strokes WHERE is_legacy")}
    assert ds.X.shape == (655, 30) and not legacy & set(ds.stroke_ids.tolist())


def test_ml_01_the_trainer_never_imports_firebase():
    code = ("import sys, touchalytics_server.trainer\n"
            "sys.exit(any('firebase' in m for m in sys.modules))")
    assert subprocess.run([sys.executable, "-c", code], cwd=trainer.Path(trainer.__file__).parents[1]).returncode == 0


# ---------------------------------------------------------------- TC-ML-02

def test_ml_02_two_trainings_agree(engine, sql, model_dir, monkeypatch):
    load_f3(sql)
    splits = []
    real = trainer.split

    def spy(ds, config):
        train, test = real(ds, config)
        splits.append((ds.stroke_ids[train].tolist(), ds.stroke_ids[test].tolist(), ds.user_ids[test]))
        return train, test

    monkeypatch.setattr(trainer, "split", spy)
    a, _ = trainer.train(engine, model_dir, CONFIG)
    b, _ = trainer.train(engine, model_dir, CONFIG)
    assert a["randomSeed"] == 42 and splits[0][:2] == splits[1][:2]
    assert {k: a[k] for k in ("phase2", "baseline", "byUseCase")} == {k: b[k] for k in ("phase2", "baseline", "byUseCase")}
    assert a["testSampleCount"] == 131 == round(655 * 0.2)
    users, n = np.unique(splits[0][2], return_counts=True)
    assert dict(zip(users.tolist(), n.tolist())) == {**{u: 12 for u in range(1, 11)}, 42: 11}


def test_ml_02_each_model_is_fitted_on_its_own_users_training_strokes(engine, sql, model_dir):
    load_f3(sql)
    _, served = trainer.train(engine, model_dir, CONFIG, always_promote=True)
    ds = trainer.load_dataset(engine, CONFIG.enroll_min)
    train, _ = trainer.split(ds, CONFIG)
    X, y = ds.X[train], ds.user_ids[train]
    assert sorted(served.models) == [*range(1, 11), 42]
    columns = [FEATURE_ORDER.index(name) for name in trainer.MODEL_FEATURES]  # D16
    for uid, pipe in served.models.items():  # the scaler's mean identifies the rows it was fitted on
        np.testing.assert_allclose(pipe[1].mean_, X[y == uid][:, columns].mean(axis=0), rtol=1e-9, atol=1e-12)


# ---------------------------------------------------------------- TC-ML-03

def test_ml_03_phase2_and_baseline_score_the_same_strokes(client, sql, monkeypatch):
    load_f3(sql)
    scored, baselines = [], []
    real_evaluate, real_fit = trainer.evaluate, trainer.Phase1Baseline.fit

    def spy_evaluate(verifier, users, X, y):
        scored.append((type(verifier).__name__, X.copy(), y.copy()))
        return real_evaluate(verifier, users, X, y)

    def spy_fit(self, X, y):
        baselines.append((self, X))
        return real_fit(self, X, y)

    monkeypatch.setattr(trainer, "evaluate", spy_evaluate)
    monkeypatch.setattr(trainer.Phase1Baseline, "fit", spy_fit)
    summary = conforms(client.post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN}), "/model/retrain", "post")

    (phase2, X2, y2), (base, Xb, yb) = scored[:2]
    assert (phase2, base) == ("PerUserIsolationForest", "Phase1Baseline")
    assert np.array_equal(X2, Xb) and np.array_equal(y2, yb) and len(y2) == summary["testSampleCount"]

    knn, X = baselines[0][0].model, baselines[0][1]
    assert type(knn).__name__ == "KNeighborsClassifier" and knn.n_neighbors == 3
    assert np.array_equal(knn._fit_X, X[:, PHASE1_INDEX])  # the contract's 11 features, unscaled

    assert [u["useCase"] for u in summary["byUseCase"]] == ["news", "swipe-game"]
    assert sum(u["testSamples"] for u in summary["byUseCase"]) == summary["testSampleCount"]
    (row,) = query(sql, "SELECT accuracy, false_accept_rate, false_reject_rate, baseline_accuracy, "
                        "test_sample_count, report FROM model_versions")
    assert row[:3] == pytest.approx([summary["phase2"][k] for k in ("accuracy", "falseAcceptRate", "falseRejectRate")])
    assert row[3] == pytest.approx(summary["baseline"]["accuracy"]) and row[4] == summary["testSampleCount"]
    assert json.loads(row[5])["byUseCase"] == summary["byUseCase"]


# ---------------------------------------------------------------- TC-ML-04

def test_ml_04_a_restart_loads_the_version_without_training(database_url, sql, tmp_path, fits, caplog):
    centers = load_f3(sql)  # distinct styles: Phase 2 wins the stranger test, so the version is current
    config = {"DATABASE_URL": database_url, "MODEL_DIR": str(tmp_path), "ADMIN_TOKEN": ADMIN_TOKEN}
    first = create_app(config)
    summary = first.test_client().post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN}).get_json()
    first.extensions["touchalytics.engine"].dispose()
    assert summary["status"] == "current"
    assert summary["strangerTest"]["phase2Eer"] < summary["strangerTest"]["baselineEer"]  # D16
    (row,) = query(sql, "SELECT version_id, algorithm, random_seed, model_path, accuracy, false_accept_rate, "
                        "false_reject_rate FROM model_versions WHERE status = 'current'")
    assert row[:3] == (summary["versionId"], "isolation-forest-per-user", 42)
    assert (tmp_path / row[3]).is_file() and None not in row[4:]

    fits.clear()
    with caplog.at_level(logging.INFO, logger=model_store.__name__):
        restarted = create_app(config)
    assert f"loaded model version {summary['versionId']}" in caplog.text and fits == []
    client = restarted.test_client()
    assert client.get("/health").get_json()["modelVersion"] == summary["versionId"]
    r = client.post("/authenticate/1", json={"features": feature_dict(typical_stroke(centers[1]))})
    assert r.status_code == 200 and r.get_json()["modelVersion"] == summary["versionId"]
    assert fits == [] and count_rows(sql, "model_versions") == 1
    restarted.extensions["touchalytics.engine"].dispose()


# ---------------------------------------------------------------- TC-ML-05

def test_ml_05_200_authentications_fit_nothing(client, engine, sql, model_dir, fits):
    centers = load_f3(sql)
    trainer.train(engine, model_dir, CONFIG, always_promote=True)
    fits.clear()
    responses = [client.post(f"/authenticate/{1 + i % 10}",
                             json={"features": feature_dict(typical_stroke(centers[1 + i % 10]))}) for i in range(200)]
    assert {r.status_code for r in responses} == {200}
    assert len({r.get_json()["modelVersion"] for r in responses}) == 1
    assert fits == [] and count_rows(sql, "model_versions") == 1

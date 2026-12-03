"""Trainer and model serving (TC-ML-01..07, Req 7.4, docs/decisions.md D12).

Synthetic users get distinct swipe styles (see conftest.user_centers), so the expected outcome of
each scenario is known. Promotion is decided on unseen strangers (D16): a per-user model can reject
a style it has never seen, while the KNN must name one of the users it knows, so with distinct
styles the per-user models win.
"""
from __future__ import annotations

import concurrent.futures
import json
import threading

import joblib
import numpy as np
import pytest

from conftest import (
    ADMIN_TOKEN, add_feature_strokes, add_legacy_stroke, assert_error, conforms, count_rows,
    enroll_synthetic, feature_dict, query, synthetic_features, typical_stroke, user_centers,
)
from touchalytics_server import create_app, model_store, trainer
from touchalytics_server.trainer import (
    PHASE1_INDEX, Phase1Baseline, TrainerConfig, evaluate, load_dataset, load_model_file, split,
)

CONFIG = TrainerConfig()


@pytest.fixture
def rng():
    return np.random.default_rng(7)


@pytest.fixture
def train_calls(monkeypatch):
    """Counts calls to the trainer made by the ModelStore (refits and retrains)."""
    calls = []
    real = model_store.train

    def spy(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(model_store, "train", spy)
    return calls


def authenticate(client, user_id, x, **extra):
    return client.post(f"/authenticate/{user_id}", json={"features": feature_dict(x), **extra})


# ---------------------------------------------------------------- TC-ML-02 (b): the formulas

class FixedPredictions:
    """A verifier whose claim result is "the prediction equals the claimed user", like Phase 1."""

    def __init__(self, predictions):
        self.predictions = np.array(predictions)

    def accepts(self, user_id, X):
        return self.predictions == user_id


def test_metrics_for_a_classifier_match_the_sdd_formulas():
    y = np.array([1, 1, 1, 1, 2, 2, 2, 3, 3, 3])          # N = 10, U = 3
    predicted = [1, 1, 1, 2, 2, 2, 2, 3, 3, 1]            # E = 2
    m = evaluate(FixedPredictions(predicted), [1, 2, 3], np.zeros((10, 1)), y)
    assert m["falseRejectRate"] == pytest.approx(0.2)     # E / N
    assert m["falseAcceptRate"] == pytest.approx(0.1)     # E / (N (U - 1))
    assert m["accuracy"] == pytest.approx(0.85)           # 1 - (FAR + FRR) / 2


class FixedDecisions:
    def __init__(self, table):
        self.table = table  # user -> accepted mask

    def accepts(self, user_id, X):
        return np.array(self.table[user_id])


def test_metrics_for_per_user_models_count_every_claim():
    y = np.array([1, 1, 2, 2])
    # User 1's model rejects one genuine stroke and accepts one of user 2's; user 2's is perfect.
    m = evaluate(FixedDecisions({1: [True, False, True, False], 2: [False, False, True, True]}),
                 [1, 2], np.zeros((4, 1)), y)
    assert m["falseRejectRate"] == pytest.approx(1 / 4)
    assert m["falseAcceptRate"] == pytest.approx(1 / 4)
    assert m["accuracy"] == pytest.approx(0.75)


def test_one_user_has_no_impostor_metrics():
    m = evaluate(FixedDecisions({5: [True, False, True]}), [5], np.zeros((3, 1)), np.array([5, 5, 5]))
    assert m == {"accuracy": None, "falseAcceptRate": None, "falseRejectRate": pytest.approx(1 / 3)}


# ---------------------------------------------------------------- TC-ML-01: what is trained on

def test_trainer_uses_only_complete_phase2_rows_of_eligible_users(engine, sql, model_dir, rng):
    centers = user_centers(rng, range(1, 11))
    enroll_synthetic(sql, centers, 60, rng)
    enroll_synthetic(sql, {40: centers[1]}, 40, rng)
    for uid in (41, 42, 43):
        sql.cursor().execute("INSERT INTO users (user_id) VALUES (%s)", (uid,))
    for i in range(50):
        add_legacy_stroke(sql, 41, f"phase1/41/{i}")
        add_legacy_stroke(sql, 42, f"phase1/42/{i}")
    add_feature_strokes(sql, 42, synthetic_features(rng, user_centers(rng, [42])[42], 55))

    summary, _ = trainer.train(engine, model_dir, CONFIG)
    assert summary["userCount"] == 11 and summary["sampleCount"] == 655
    excluded = {e["userId"]: (e["reason"], e["strokeCount"]) for e in summary["excludedUsers"]}
    assert excluded == {40: ("too_few_strokes", 40), 41: ("legacy_only", 0), 43: ("too_few_strokes", 0)}
    assert summary["excludedRows"] == {"legacy": 100, "incomplete": 0, "otherSwiper": 0, "lockedSession": 0}

    ds = load_dataset(engine, CONFIG.enroll_min)
    legacy_ids = {r[0] for r in query(sql, "SELECT stroke_id FROM strokes WHERE is_legacy")}
    assert not legacy_ids & set(ds.stroke_ids.tolist())
    assert ds.X.shape == (655, 30) and np.isfinite(ds.X).all()


# ---------------------------------------------------------------- TC-ML-02 (a), TC-ML-03

def test_split_and_metrics_are_reproducible(engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, range(1, 6)), 60, rng)
    ds = load_dataset(engine, CONFIG.enroll_min)
    a_train, a_test = split(ds, CONFIG)
    b_train, b_test = split(ds, CONFIG)
    assert ds.stroke_ids[a_test].tolist() == ds.stroke_ids[b_test].tolist()
    _, per_user = np.unique(ds.user_ids[a_test], return_counts=True)
    assert len(a_test) == 60 and per_user.tolist() == [12] * 5  # 20 %, stratified by user

    first, _ = trainer.train(engine, model_dir, CONFIG)
    second, _ = trainer.train(engine, model_dir, CONFIG)
    for key in ("phase2", "baseline", "baselineScaled", "byUseCase", "testSampleCount"):
        assert first[key] == second[key]
    assert first["versionId"] != second["versionId"]


def test_report_has_phase2_baseline_and_use_cases(engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, range(1, 5)), 60, rng)
    summary, _ = trainer.train(engine, model_dir, CONFIG)
    for key in ("phase2", "baseline", "baselineScaled"):
        assert set(summary[key]) == {"accuracy", "falseAcceptRate", "falseRejectRate"}
    assert [u["useCase"] for u in summary["byUseCase"]] == ["news", "swipe-game"]
    assert sum(u["testSamples"] for u in summary["byUseCase"]) == summary["testSampleCount"]


def test_baseline_uses_exactly_the_eleven_phase1_features_unscaled():
    X = np.random.default_rng(0).normal(size=(30, 30))
    y = np.repeat([1, 2, 3], 10)
    b = Phase1Baseline().fit(X, y)
    assert b.model.n_neighbors == 3 and b.model.n_features_in_ == 11
    assert len(PHASE1_INDEX) == 11


def test_each_user_model_sees_only_that_users_strokes(engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, [1, 2, 3]), 60, rng)
    _, served = trainer.train(engine, model_dir, CONFIG, always_promote=True)
    assert sorted(served.models) == [1, 2, 3]
    assert {m[-1].n_estimators for m in served.models.values()} == {100}
    assert {m[1].n_samples_seen_ for m in served.models.values()} == {48}  # 80 % of 60
    assert {m[-1].n_features_in_ for m in served.models.values()} == {12}  # D16 MODEL_FEATURES


# ---------------------------------------------------------------- TC-ML-04: save, promote, reload

def test_version_is_saved_and_promoted_when_it_beats_the_baseline(engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, range(1, 6)), 60, rng)
    summary, served = trainer.train(engine, model_dir, CONFIG)
    stranger = summary["strangerTest"]
    assert stranger["pairs"] == 20 and stranger["phase2Eer"] < stranger["baselineEer"]  # D16
    assert summary["phase2"]["accuracy"] > 0.85
    assert summary["status"] == "current" and served.version_id == summary["versionId"]

    (row,) = query(sql, "SELECT status, algorithm, random_seed, user_count, sample_count, test_sample_count, "
                        "accuracy, baseline_accuracy, model_path, hyperparameters, report FROM model_versions")
    assert row[:6] == ("current", "isolation-forest-per-user", 42, 5, 300, 60)
    assert row[6] == pytest.approx(summary["phase2"]["accuracy"])
    assert row[7] == pytest.approx(summary["baseline"]["accuracy"])
    assert (model_dir / row[8]).is_file()
    assert json.loads(row[9])["contamination"] == 0.2
    assert json.loads(row[9])["features"] == list(trainer.MODEL_FEATURES)
    assert json.loads(row[10])["excludedRows"] == summary["excludedRows"]


def test_version_that_loses_to_the_baseline_stays_a_candidate(engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, range(1, 6)), 60, rng)  # Phase 1 features separate users too
    first, _ = trainer.train(engine, model_dir, CONFIG, always_promote=True)
    weak = TrainerConfig(features=("phoneOrientation",))  # always 0: no user can be told apart
    summary, served = trainer.train(engine, model_dir, weak)
    assert summary["strangerTest"]["phase2Eer"] > summary["strangerTest"]["baselineEer"]
    assert summary["status"] == "candidate" and served is None
    assert query(sql, "SELECT version_id FROM model_versions WHERE status = 'current'") == [(first["versionId"],)]


def test_restart_loads_the_current_version_without_training(database_url, sql, model_dir, rng, train_calls):
    enroll_synthetic(sql, user_centers(rng, [1, 2, 3]), 60, rng)
    centers = user_centers(np.random.default_rng(7), [1, 2, 3])  # same rng seed as the fixture
    first = create_app({"DATABASE_URL": database_url, "MODEL_DIR": str(model_dir)})
    r = authenticate(first.test_client(), 1, typical_stroke(centers[1]))
    assert r.status_code == 200 and len(train_calls) == 1
    version = r.get_json()["modelVersion"]
    first.extensions["touchalytics.engine"].dispose()

    restarted = create_app({"DATABASE_URL": database_url, "MODEL_DIR": str(model_dir)})
    client = restarted.test_client()
    assert client.get("/health").get_json()["modelVersion"] == version
    assert authenticate(client, 2, typical_stroke(centers[2])).get_json()["modelVersion"] == version
    assert len(train_calls) == 1 and count_rows(sql, "model_versions") == 1
    restarted.extensions["touchalytics.engine"].dispose()


def test_missing_model_file_is_retrained_on_demand(database_url, engine, sql, model_dir, rng):
    enroll_synthetic(sql, user_centers(rng, [1, 2]), 60, rng)
    summary, _ = trainer.train(engine, model_dir, CONFIG, always_promote=True)
    (name,) = query(sql, "SELECT model_path FROM model_versions")[0]
    (model_dir / name).unlink()
    app = create_app({"DATABASE_URL": database_url, "MODEL_DIR": str(model_dir)})
    r = authenticate(app.test_client(), 1, np.zeros(30))
    assert r.status_code == 200 and r.get_json()["modelVersion"] > summary["versionId"]
    app.extensions["touchalytics.engine"].dispose()


@pytest.mark.parametrize("name", ["../escape.joblib", "/etc/model.joblib", "model.pkl", "sub/model.joblib"])
def test_model_files_are_only_loaded_from_the_model_directory(model_dir, name):
    with pytest.raises(ValueError):
        load_model_file(model_dir, name)


def test_incompatible_model_file_is_refused(model_dir):
    joblib.dump({"format": 1, "feature_order": ["startX"], "models": {}}, model_dir / "old.joblib")
    with pytest.raises(ValueError):
        load_model_file(model_dir, "old.joblib")


# ---------------------------------------------------------------- TC-ML-05: no training per request

def test_authentication_uses_the_in_memory_model(client, engine, sql, model_dir, rng, train_calls):
    centers = user_centers(rng, [1, 2, 3])
    enroll_synthetic(sql, centers, 60, rng)
    trainer.train(engine, model_dir, CONFIG, always_promote=True)
    versions = {authenticate(client, 1 + i % 3, typical_stroke(centers[1 + i % 3])).get_json()["modelVersion"]
                for i in range(200)}
    assert len(versions) == 1 and train_calls == []
    assert count_rows(sql, "model_versions") == 1 and count_rows(sql, "auth_events") == 200


# ---------------------------------------------------------------- TC-ML-06: new and unenrolled users

def test_new_user_triggers_exactly_one_refit(app, client, engine, sql, model_dir, rng, train_calls):
    centers = user_centers(rng, [1, 2, 13])
    enroll_synthetic(sql, {1: centers[1], 2: centers[2]}, 60, rng)
    old, _ = trainer.train(engine, model_dir, CONFIG, always_promote=True)
    enroll_synthetic(sql, {13: centers[13]}, 50, rng)
    with sql.cursor() as cur:
        cur.execute("INSERT INTO users (user_id) VALUES (14)")
    add_feature_strokes(sql, 14, synthetic_features(rng, centers[1], 49))

    barrier = threading.Barrier(5)

    def first_call(_):
        barrier.wait()
        r = authenticate(app.test_client(), 13, typical_stroke(centers[13]))
        return r.status_code, r.get_json()["modelVersion"]

    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(first_call, range(5)))
    assert len(train_calls) == 1 and train_calls[0] == {"always_promote": True}
    assert {s for s, _ in results} == {200} and len({v for _, v in results}) == 1
    new_version = results[0][1]
    assert new_version != old["versionId"] and count_rows(sql, "model_versions") == 2
    assert query(sql, "SELECT version_id FROM model_versions WHERE status = 'current'") == [(new_version,)]

    assert authenticate(client, 13, typical_stroke(centers[13])).get_json()["modelVersion"] == new_version
    r = authenticate(client, 14, typical_stroke(centers[1]))
    body = assert_error(r, "/authenticate/{userId}", "post", 400, "NOT_ENROLLED")
    assert "49 of the 50" in body["message"]
    assert len(train_calls) == 1 and count_rows(sql, "model_versions") == 2


# ---------------------------------------------------------------- TC-ML-07: one enrolled user

def test_a_single_enrolled_user_is_served(client, sql, rng):
    centers = user_centers(rng, [12])
    enroll_synthetic(sql, centers, 60, rng)
    r = authenticate(client, 12, typical_stroke(centers[12]))
    assert r.status_code == 200 and conforms(r, "/authenticate/{userId}", "post")["match"] is True

    r = client.post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN})
    summary = conforms(r, "/model/retrain", "post")
    assert summary["status"] == "current" and summary["userCount"] == 1
    assert summary["phase2"]["accuracy"] is None and summary["phase2"]["falseAcceptRate"] is None
    assert "baseline" not in summary
    (row,) = query(sql, "SELECT accuracy, false_accept_rate, baseline_accuracy FROM model_versions "
                        "WHERE status = 'current'")
    assert row == (None, None, None)


def test_no_eligible_user_is_not_trained(client, sql, rng):
    enroll_synthetic(sql, user_centers(rng, [12]), 30, rng)
    r = client.post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN})
    summary = conforms(r, "/model/retrain", "post")
    assert summary["status"] == "not_trained" and summary["versionId"] is None
    assert count_rows(sql, "model_versions") == 0


# ---------------------------------------------------------------- matching behaviour

def test_genuine_strokes_match_and_impostor_strokes_do_not(client, engine, sql, model_dir, rng):
    centers = user_centers(rng, [1, 2, 3, 4])
    enroll_synthetic(sql, centers, 80, rng)
    trainer.train(engine, model_dir, CONFIG, always_promote=True)
    fresh = np.random.default_rng(99)
    genuine = [authenticate(client, 1, x).get_json()["match"] for x in synthetic_features(fresh, centers[1], 40)]
    impostor = [authenticate(client, 1, x).get_json()["match"] for x in synthetic_features(fresh, centers[2], 40)]
    assert sum(genuine) >= 28  # contamination 0.2 rejects some genuine strokes by design
    assert sum(impostor) == 0


def test_every_result_is_logged_as_an_auth_event(client, engine, sql, model_dir, rng):
    centers = user_centers(rng, [1, 2])
    enroll_synthetic(sql, centers, 60, rng)
    trainer.train(engine, model_dir, CONFIG, always_promote=True)
    r = authenticate(client, 1, typical_stroke(centers[2]), clientStrokeId="6f1c2d4e-1111-4222-8333-944455556666",
                     sessionTag="eval-3", clientSequence=7, swiperLabel="B")
    body = r.get_json()
    assert query(sql, "SELECT claimed_user_id, model_version_id, matched, client_stroke_id, session_tag, "
                      "client_sequence, swiper_label FROM auth_events") == [
        (1, body["modelVersion"], int(body["match"]), "6f1c2d4e-1111-4222-8333-944455556666", "eval-3", 7, "B")]


# ---------------------------------------------------------------- POST /model/retrain (D10)

@pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}])
def test_retrain_needs_the_admin_token(client, sql, headers):
    r = client.post("/model/retrain", headers=headers)
    assert_error(r, "/model/retrain", "post", 401, "UNAUTHORIZED")
    assert count_rows(sql, "model_versions") == 0


def test_retrain_is_disabled_without_a_configured_token(database_url, model_dir, sql):
    app = create_app({"DATABASE_URL": database_url, "MODEL_DIR": str(model_dir), "ADMIN_TOKEN": None})
    r = app.test_client().post("/model/retrain", headers={"X-Admin-Token": "anything"})
    assert r.status_code == 401
    app.extensions["touchalytics.engine"].dispose()


def test_retrain_returns_the_summary(client, sql, rng):
    enroll_synthetic(sql, user_centers(rng, [1, 2, 3]), 60, rng)
    r = client.post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN})
    summary = conforms(r, "/model/retrain", "post")
    assert summary["status"] == "current" and summary["userCount"] == 3
    assert client.get("/health").get_json()["modelVersion"] == summary["versionId"]


def test_concurrent_retrain_is_409(app, client, sql):
    store = app.extensions["touchalytics.model_store"]
    held = threading.Event()
    release = threading.Event()

    def hold():
        with store._lock:
            held.set()
            release.wait(10)

    t = threading.Thread(target=hold)
    t.start()
    held.wait(10)
    try:
        r = client.post("/model/retrain", headers={"X-Admin-Token": ADMIN_TOKEN})
        assert_error(r, "/model/retrain", "post", 409, "RETRAIN_IN_PROGRESS")
    finally:
        release.set()
        t.join()


# ---------------------------------------------------------------- CLI

def test_cli_trains_and_prints_the_summary(database_url, sql, tmp_path, rng, monkeypatch, capsys):
    enroll_synthetic(sql, user_centers(rng, [1, 2]), 60, rng)  # 2 users: promoted, no stranger test
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert trainer.main(["--model-dir", str(tmp_path)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "current" and summary["userCount"] == 2
    assert len(list(tmp_path.glob("model-*.joblib"))) == 1

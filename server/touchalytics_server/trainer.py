"""Trainer (SDD Section 8 as amended by docs/decisions.md D12): one Isolation Forest per user.

Steps, run from the CLI, from POST /model/retrain, and by the once-per-user refit:
 1. Load non-legacy strokes with all 30 features from MySQL, counting excluded rows (Req 7.4.1, 7.4.2).
 2. Exclude users who are not enrolled (7.4.3, balanced per use case as D14 defines), naming
    each and the reason.
 3. Split 80/20, stratified by user, with seed 42 (7.4.5).
 4. Fit StandardScaler + IsolationForest for each user on that user's training strokes only, on
    MODEL_FEATURES: the 11 Phase 1 features plus mid-stroke finger orientation (D16).
 5. Fit the Phase 1 baseline (KNN, k = 3, the 11 Phase 1 features, unscaled) on the same split (7.4.5.2).
 6. Score both as verifiers on the held-out strokes: accuracy, FAR, FRR, and accuracy per use case.
 7. Compare both on unseen strangers (D16): each user in turn is held out entirely, and each
    remaining user's model must tell that stranger from its owner's held-out strokes. The score
    is the equal error rate, averaged over every (stranger, owner) pair.
 8. Save the model file, then insert its model_versions row. It becomes current only if its
    stranger EER is below the baseline's, if fewer than 3 users are trained (no stranger can be
    held out), or if it is a refit adding a user (SDD 11.2).

Evaluation (D12). Every held-out stroke is a genuine claim for its own user and an impostor claim
against each of the other U - 1 users. With N held-out strokes:
    FRR = rejected genuine claims / N
    FAR = accepted impostor claims / (N x (U - 1))
    accuracy = 1 - (FAR + FRR) / 2
The baseline is scored the same way (a claim matches when KNN predicts the claimed user), so for
it FRR = E / N and FAR = E / (N x (U - 1)) with E misclassified strokes, as SDD 8.1 states.
These are reported. They do not decide promotion: every impostor here is an enrolled user the
KNN was trained on, which is identification, not the verification task (D16).

Usage: DATABASE_URL=... python -m touchalytics_server.trainer [--model-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy.engine import Engine

from .enrollment import enrolled_count
from . import repository as repo
from .features import FEATURE_COLUMNS, FEATURE_ORDER, PHASE1_FEATURES

log = logging.getLogger(__name__)

ALGORITHM = "isolation-forest-per-user"
MODEL_FORMAT = 1
PHASE1_INDEX = [FEATURE_ORDER.index(name) for name in PHASE1_FEATURES]
# D16: chosen by forward selection on the 2026-12-02 phone data. Of the 19 Phase 2 features only
# finger orientation lowered the stranger EER by a point or more; all 30 did worst.
MODEL_FEATURES = (*PHASE1_FEATURES, "midStrokeFingerOrientation")
DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[1] / "models"  # server/models, gitignored


@dataclass(frozen=True)
class TrainerConfig:
    enroll_min: int = 50
    random_seed: int = 42
    test_size: float = 0.2
    n_estimators: int = 100
    contamination: float = 0.2  # share of a user's own training strokes treated as outliers (D16)
    features: tuple[str, ...] = MODEL_FEATURES

    def hyperparameters(self) -> dict:
        return {"scaler": "standard", "n_estimators": self.n_estimators,
                "contamination": self.contamination, "test_size": self.test_size,
                "features": list(self.features)}


# ---------------------------------------------------------------- data

@dataclass
class Dataset:
    stroke_ids: np.ndarray
    user_ids: np.ndarray
    use_cases: np.ndarray
    X: np.ndarray                 # one row per stroke, columns in FEATURE_ORDER
    excluded_users: list[dict]
    excluded_rows: dict

    @property
    def users(self) -> list[int]:
        return sorted(set(self.user_ids.tolist()))


def load_dataset(engine: Engine, enroll_min: int) -> Dataset:
    with engine.connect() as conn:
        registered = repo.list_user_ids(conn)
        rows = repo.load_training_rows(conn)
        use_cases = repo.use_case_names(conn)

    legacy = incomplete = 0
    excluded_strokes: dict[str, int] = defaultdict(int)
    legacy_users: set[int] = set()
    by_user: dict[int, list] = defaultdict(list)
    for row in rows:
        m = row._mapping
        if m["is_legacy"]:
            legacy += 1
            legacy_users.add(m["user_id"])
            continue
        if m["excluded_reason"] is not None:  # another swiper, or a locked session (D13)
            excluded_strokes[m["excluded_reason"]] += 1
            continue
        values = [m[c] for c in FEATURE_COLUMNS]
        if any(v is None for v in values):
            incomplete += 1
            continue
        by_user[m["user_id"]].append((m["stroke_id"], m["use_case"], values))

    kept, excluded = [], []
    for uid in registered:
        strokes = by_user.get(uid, [])
        by_use_case = {name: 0 for name in use_cases}
        for _, use_case, _ in strokes:
            by_use_case[use_case] = by_use_case.get(use_case, 0) + 1
        count = enrolled_count(by_use_case, enroll_min)  # the same number GET /count reports (D14)
        if count >= enroll_min:
            kept.extend((uid, *s) for s in strokes)  # every stroke trains, not only the counted ones
        elif not strokes and uid in legacy_users:
            excluded.append({"userId": uid, "reason": "legacy_only", "strokeCount": 0})
        else:
            excluded.append({"userId": uid, "reason": "too_few_strokes", "strokeCount": count})
    kept.sort(key=lambda s: s[1])  # by stroke ID, so the split depends only on the data

    return Dataset(
        stroke_ids=np.array([s[1] for s in kept], dtype=np.int64),
        user_ids=np.array([s[0] for s in kept], dtype=np.int64),
        use_cases=np.array([s[2] for s in kept], dtype=object),
        X=np.array([s[3] for s in kept], dtype=np.float64).reshape(len(kept), len(FEATURE_ORDER)),
        excluded_users=excluded,
        excluded_rows={"legacy": legacy, "incomplete": incomplete,
                       "otherSwiper": excluded_strokes["other-swiper"],
                       "lockedSession": excluded_strokes["locked-session"]},
    )


def split(ds: Dataset, config: TrainerConfig) -> tuple[np.ndarray, np.ndarray]:
    """Fixed-seed stratified split, returning row indices (train, test)."""
    return train_test_split(np.arange(len(ds.user_ids)), test_size=config.test_size,
                            random_state=config.random_seed, stratify=ds.user_ids)


# ---------------------------------------------------------------- models

class PerUserIsolationForest:
    """One scaler + Isolation Forest per user, each fitted on that user's strokes only."""

    def __init__(self, config: TrainerConfig):
        self.config = config
        self.models: dict[int, Pipeline] = {}

    def fit(self, X: np.ndarray, y: np.ndarray) -> "PerUserIsolationForest":
        # The column choice is the pipeline's first step, so a saved model takes the full row in
        # FEATURE_ORDER and the service needs no feature list of its own.
        columns = [FEATURE_ORDER.index(name) for name in self.config.features]
        for uid in sorted(set(y.tolist())):
            pipe = make_pipeline(
                ColumnTransformer([("features", "passthrough", columns)]),
                StandardScaler(),
                IsolationForest(n_estimators=self.config.n_estimators,
                                contamination=self.config.contamination,
                                random_state=self.config.random_seed))
            self.models[int(uid)] = pipe.fit(X[y == uid])
        return self

    def accepts(self, user_id: int, X: np.ndarray) -> np.ndarray:
        return self.models[user_id].predict(X) == 1  # 1 = inlier, -1 = outlier

    def score(self, user_id: int, X: np.ndarray) -> np.ndarray:
        """Higher = more like the owner."""
        return self.models[user_id].score_samples(X)


class Phase1Baseline:
    """KNN with k = 3 on the 11 Phase 1 features, unscaled as Phase 1 ran it (D8)."""

    def __init__(self, scaled: bool = False):
        knn = KNeighborsClassifier(n_neighbors=3)
        self.model = make_pipeline(StandardScaler(), knn) if scaled else knn

    def fit(self, X: np.ndarray, y: np.ndarray) -> "Phase1Baseline":
        self.model.fit(X[:, PHASE1_INDEX], y)
        return self

    def accepts(self, user_id: int, X: np.ndarray) -> np.ndarray:
        return self.model.predict(X[:, PHASE1_INDEX]) == user_id

    def score(self, user_id: int, X: np.ndarray) -> np.ndarray:
        """The share of the 3 neighbours that belong to the claimed user."""
        classes = list(self.model.classes_)
        return self.model.predict_proba(X[:, PHASE1_INDEX])[:, classes.index(user_id)]


def evaluate(verifier, users: list[int], X: np.ndarray, y: np.ndarray) -> dict:
    """Score every held-out stroke as a claim for every trained user (see the module docstring)."""
    n, u = len(y), len(users)
    if n == 0:
        raise ValueError("no held-out strokes to evaluate")
    false_rejects = false_accepts = 0
    for uid in users:
        accepted = verifier.accepts(uid, X)
        genuine = y == uid
        false_rejects += int(np.sum(genuine & ~accepted))
        false_accepts += int(np.sum(~genuine & accepted))
    frr = false_rejects / n
    if u < 2:  # no impostor claims exist
        return {"accuracy": None, "falseAcceptRate": None, "falseRejectRate": frr}
    far = false_accepts / (n * (u - 1))
    return {"accuracy": 1 - (far + frr) / 2, "falseAcceptRate": far, "falseRejectRate": frr}


def equal_error_rate(genuine: np.ndarray, impostor: np.ndarray) -> float:
    """The error where false rejects equal false accepts, accepting a score >= the threshold."""
    genuine, impostor = np.sort(genuine), np.sort(impostor)
    thresholds = np.unique(np.concatenate([genuine, impostor, [np.inf]]))
    frr = np.searchsorted(genuine, thresholds, side="left") / len(genuine)
    far = 1 - np.searchsorted(impostor, thresholds, side="left") / len(impostor)
    i = int(np.argmin(np.abs(frr - far)))
    return float((frr[i] + far[i]) / 2)


def stranger_comparison(ds: Dataset, train_idx: np.ndarray, test_idx: np.ndarray,
                        model: PerUserIsolationForest) -> Optional[dict]:
    """D16: the verification task. Each user in turn is a stranger to everything trained; each
    remaining user's verifier separates that user's held-out strokes from all the stranger's.
    None with fewer than 3 users, since a KNN of one remaining user cannot be scored."""
    users = ds.users
    if len(users) < 3:
        return None
    phase2, baseline = [], []
    for stranger in users:
        unseen = ds.X[ds.user_ids == stranger]
        rest = train_idx[ds.user_ids[train_idx] != stranger]
        knn = Phase1Baseline().fit(ds.X[rest], ds.user_ids[rest])  # never sees the stranger
        for owner in users:
            held_out = test_idx[ds.user_ids[test_idx] == owner]
            if owner == stranger or len(held_out) == 0:
                continue
            # The owner's forest never sees another user's strokes, so it needs no refit.
            phase2.append(equal_error_rate(model.score(owner, ds.X[held_out]), model.score(owner, unseen)))
            baseline.append(equal_error_rate(knn.score(owner, ds.X[held_out]), knn.score(owner, unseen)))
    return {"phase2Eer": float(np.mean(phase2)), "baselineEer": float(np.mean(baseline)),
            "pairs": len(phase2)}


# ---------------------------------------------------------------- saved models

@dataclass(frozen=True)
class ServedModel:
    """A loaded model version, as the service uses it for /authenticate."""
    version_id: int
    models: dict[int, Pipeline]

    def accepts(self, user_id: int, features: dict) -> bool:
        x = np.array([[float(features[name]) for name in FEATURE_ORDER]])
        return bool(self.models[user_id].predict(x)[0] == 1)


def save_model_file(model_dir: Path, models: dict[int, Pipeline], trained_at: datetime) -> str:
    model_dir.mkdir(parents=True, exist_ok=True)
    name = f"model-{trained_at:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}.joblib"
    joblib.dump({"format": MODEL_FORMAT, "algorithm": ALGORITHM,
                 "feature_order": list(FEATURE_ORDER), "models": models}, model_dir / name)
    return name


def load_model_file(model_dir: Path, name: str) -> dict[int, Pipeline]:
    """Load a file this service wrote. joblib files can run code when loaded, so only plain file
    names inside the model directory are accepted, never paths."""
    if Path(name).name != name or not name.endswith(".joblib"):
        raise ValueError(f"refusing to load model path {name!r}")
    bundle = joblib.load(model_dir / name)
    if bundle.get("format") != MODEL_FORMAT or bundle.get("feature_order") != list(FEATURE_ORDER):
        raise ValueError(f"{name} was saved with an incompatible format or feature order")
    return bundle["models"]


# ---------------------------------------------------------------- the trainer

def _iso(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def train(engine: Engine, model_dir: Path, config: TrainerConfig, *,
          always_promote: bool = False) -> tuple[dict, Optional[ServedModel]]:
    """Run the trainer. Returns the TrainingSummary and, if the new version became current, the
    model to serve."""
    now = datetime.now(timezone.utc)
    trained_at = now.replace(microsecond=now.microsecond // 1000 * 1000)
    ds = load_dataset(engine, config.enroll_min)
    users = ds.users
    summary: dict = {
        "status": "not_trained", "versionId": None, "trainedAt": _iso(trained_at),
        "algorithm": ALGORITHM, "enrollMin": config.enroll_min, "randomSeed": config.random_seed,
        "userCount": len(users), "sampleCount": len(ds.user_ids), "testSampleCount": 0,
        "excludedUsers": ds.excluded_users, "excludedRows": ds.excluded_rows,
    }
    if not users:
        log.info("not trained: no user has %d Phase 2 strokes", config.enroll_min)
        return summary, None

    train_idx, test_idx = split(ds, config)
    X_train, y_train = ds.X[train_idx], ds.user_ids[train_idx]
    X_test, y_test = ds.X[test_idx], ds.user_ids[test_idx]
    model = PerUserIsolationForest(config).fit(X_train, y_train)
    summary["testSampleCount"] = len(test_idx)
    summary["phase2"] = evaluate(model, users, X_test, y_test)
    if len(users) >= 2:
        summary["baseline"] = evaluate(Phase1Baseline().fit(X_train, y_train), users, X_test, y_test)
        summary["baselineScaled"] = evaluate(Phase1Baseline(scaled=True).fit(X_train, y_train),
                                             users, X_test, y_test)
    use_cases = ds.use_cases[test_idx]
    summary["byUseCase"] = [
        {"useCase": uc, "testSamples": int(np.sum(use_cases == uc)),
         "accuracy": evaluate(model, users, X_test[use_cases == uc], y_test[use_cases == uc])["accuracy"]}
        for uc in sorted(set(use_cases.tolist()))
    ]

    comparison = stranger_comparison(ds, train_idx, test_idx, model)
    if comparison is not None:
        summary["strangerTest"] = comparison
    promote = always_promote or comparison is None or comparison["phase2Eer"] < comparison["baselineEer"]
    summary["status"] = "current" if promote else "candidate"

    name = save_model_file(model_dir, model.models, trained_at)
    p2, base = summary["phase2"], summary.get("baseline", {})
    report = {k: v for k, v in summary.items() if k != "versionId"}
    try:
        with engine.begin() as conn:
            version_id = repo.insert_model_version(conn, {
                "trained_at": trained_at.replace(tzinfo=None), "algorithm": ALGORITHM,
                "hyperparameters": json.dumps(config.hyperparameters()),
                "random_seed": config.random_seed, "enroll_min": config.enroll_min,
                "user_count": len(users), "sample_count": len(ds.user_ids),
                "test_sample_count": len(test_idx),
                "accuracy": p2["accuracy"], "false_accept_rate": p2["falseAcceptRate"],
                "false_reject_rate": p2["falseRejectRate"],
                "baseline_accuracy": base.get("accuracy"),
                "baseline_false_accept_rate": base.get("falseAcceptRate"),
                "baseline_false_reject_rate": base.get("falseRejectRate"),
                "report": json.dumps(report), "model_path": name,
            }, make_current=promote)
    except Exception:
        (model_dir / name).unlink(missing_ok=True)  # no row points at it
        raise
    summary["versionId"] = version_id
    log.info("trained model version %d (%s, %d users, %d samples)",
             version_id, summary["status"], len(users), len(ds.user_ids))
    return summary, ServedModel(version_id, model.models) if promote else None


def main(argv: Optional[list[str]] = None) -> int:
    from . import ENROLL_MIN
    from .db import make_engine

    parser = argparse.ArgumentParser(description="Train and evaluate a Touchalytics model from MySQL.")
    parser.add_argument("--model-dir", type=Path,
                        default=Path(os.environ.get("TOUCHALYTICS_MODEL_DIR", DEFAULT_MODEL_DIR)))
    parser.add_argument("--contamination", type=float, default=TrainerConfig.contamination)
    parser.add_argument("--seed", type=int, default=TrainerConfig.random_seed)
    args = parser.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        parser.error("set DATABASE_URL, e.g. mysql+pymysql://user:password@127.0.0.1:3306/touchalytics")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = make_engine(url)
    config = TrainerConfig(enroll_min=int(os.environ.get("TOUCHALYTICS_ENROLL_MIN", ENROLL_MIN)),
                           random_seed=args.seed, contamination=args.contamination)
    summary, _ = train(engine, args.model_dir, config)
    json.dump(summary, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

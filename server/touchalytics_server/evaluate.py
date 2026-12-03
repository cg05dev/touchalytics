"""Offline evaluation of verifiers on recorded phone data (docs/decisions.md D16).

The project verifies a claimed user: each swipe answers "is this still the user who logged in?".
These protocols measure that, and never hold out random strokes, since swipes from one sitting
look alike:

* sessions - 5-fold, whole sessions held out. Every held-out stroke is claimed as every trained
  user: genuine if its swiper is that user, impostor otherwise. Gives FAR and FRR.
* stranger - each person in turn is held out entirely; the others are trained, and the stranger's
  strokes are claimed as each of them. Gives the FAR against someone the system has never seen.
* handoffs - each labelled session with a handoff in turn: train on every other session, score its
  strokes in order as claims for the account owner, and replay them through the lock (K of N),
  as replay.py does with the results the phone recorded.
* solo - each single-swiper session in turn, scored the same way: how often the genuine user is
  locked out.

The swiper of a stroke is its swiper label, or the account owner when it has none (D13). Strokes
excluded as locked-session are left out: nobody recorded who made them.

    DATABASE_URL=... python -m touchalytics_server.evaluate [--policy 7,10 ...] [--select-features]
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import FEATURE_ORDER, PHASE1_FEATURES
from .replay import Window, replay_session
from .trainer import MODEL_FEATURES, Phase1Baseline, PerUserIsolationForest, TrainerConfig, equal_error_rate

DEFAULT_POLICIES = ((5, 8), (7, 10))


@dataclass
class Data:
    account: np.ndarray   # the user logged in
    person: np.ndarray    # who swiped
    session: np.ndarray   # session tag
    label: np.ndarray     # swiper label or None
    X: np.ndarray         # FEATURE_ORDER columns


def load(engine) -> Data:
    from . import repository
    with engine.connect() as conn:
        rows = repository.load_evaluation_rows(conn)
    rows = [r for r in rows if None not in r[3:]]
    names: dict[str, int] = {}  # a label that is not a user ID ("amy") becomes its own person

    def person(account: int, label: Optional[str]) -> int:
        if not label:
            return account
        if label.isdigit():
            return int(label)
        return names.setdefault(label, -1 - len(names))

    return Data(
        account=np.array([r[0] for r in rows], dtype=np.int64),
        person=np.array([person(r[0], r[2]) for r in rows], dtype=np.int64),
        session=np.array([r[1] for r in rows], dtype=object),
        label=np.array([r[2] for r in rows], dtype=object),
        X=np.array([r[3:] for r in rows], dtype=np.float64).reshape(len(rows), len(FEATURE_ORDER)),
    )


Make = Callable[[], object]  # a fresh verifier with fit(X, y) and accepts(user_id, X)


def isolation_forest(features=MODEL_FEATURES, contamination=0.2) -> Make:
    return lambda: PerUserIsolationForest(TrainerConfig(features=tuple(features), contamination=contamination))


def knn(scaled: bool = False) -> Make:
    return lambda: Phase1Baseline(scaled=scaled)


def _fit(make: Make, d: Data, rows: np.ndarray):
    return make().fit(d.X[rows], d.person[rows])


def sessions(d: Data, make: Make) -> tuple[float, float]:
    """(FAR, FRR) with whole sessions held out."""
    fa = ni = fr = ng = 0
    for train, test in GroupKFold(n_splits=5).split(d.X, d.person, d.session):
        model = _fit(make, d, train)
        for u in sorted(set(d.person[train].tolist())):
            accepted, genuine = model.accepts(u, d.X[test]), d.person[test] == u
            fr += int(np.sum(genuine & ~accepted)); ng += int(genuine.sum())
            fa += int(np.sum(~genuine & accepted)); ni += int((~genuine).sum())
    return fa / max(ni, 1), fr / max(ng, 1)


def stranger(d: Data, make: Make) -> float:
    """FAR when the impostor is a person the system has never seen."""
    fa = ni = 0
    for s in sorted(set(d.person.tolist())):
        model = _fit(make, d, np.where(d.person != s)[0])
        for u in sorted(set(d.person[d.person != s].tolist())):
            fa += int(model.accepts(u, d.X[d.person == s]).sum()); ni += int((d.person == s).sum())
    return fa / max(ni, 1)


def _sessions_in_order(d: Data):
    return list(dict.fromkeys(d.session.tolist()))


def handoffs(d: Data, make: Make, policies=DEFAULT_POLICIES) -> dict:
    """Per policy: detection times, handoffs never locked, and false locks, as replay.py reports."""
    out = {p: {"detections": [], "never": 0, "falseLocks": 0} for p in policies}
    count = 0
    for tag in _sessions_in_order(d):
        rows = np.where(d.session == tag)[0]
        if len({l for l in d.label[rows] if l}) < 2:
            continue  # no handoff in this session
        count += 1
        matched = _fit(make, d, np.where(d.session != tag)[0]).accepts(int(d.account[rows[0]]), d.X[rows])
        events = [{"swiper_label": d.label[i] or None, "matched": bool(m), "client_sequence": j}
                  for j, (i, m) in enumerate(zip(rows, matched))]
        for p in policies:
            det, never, false = replay_session(events, *p)
            out[p]["detections"] += det; out[p]["never"] += never; out[p]["falseLocks"] += false
    return {"handoffSessions": count, "byPolicy": out}


def solo(d: Data, make: Make, policies=DEFAULT_POLICIES, min_strokes: int = 10) -> dict:
    """Per policy: (false locks, genuine swipes) over sessions with a single swiper."""
    out = {p: [0, 0] for p in policies}
    for tag in _sessions_in_order(d):
        rows = np.where(d.session == tag)[0]
        owner = int(d.account[rows[0]])
        if len(set(d.person[rows].tolist())) != 1 or len(rows) < min_strokes:
            continue
        others = np.where(d.session != tag)[0]
        if np.sum(d.person[others] == owner) < 40:
            continue  # too little of the owner left to train on
        matched = _fit(make, d, others).accepts(owner, d.X[rows])
        for p in policies:
            window = Window(*p)
            for j, m in enumerate(matched):
                if window.add(j, bool(m)):
                    out[p][0] += 1
                    window = Window(*p)
            out[p][1] += len(rows)
    return out


def stranger_eer(d: Data, features, trees: int = 200) -> float:
    """Mean equal error rate of per-user forests: owner's held-out sessions vs everyone else."""
    columns = [FEATURE_ORDER.index(f) for f in features]
    rates = []
    for u in sorted(set(d.person.tolist())):
        mine, others = np.where(d.person == u)[0], np.where(d.person != u)[0]
        genuine, impostor = [], []
        for train, test in GroupKFold(n_splits=5).split(mine, groups=d.session[mine]):
            m = make_pipeline(StandardScaler(), IsolationForest(n_estimators=trees, random_state=42))
            m.fit(d.X[mine[train]][:, columns])
            genuine.append(m.score_samples(d.X[mine[test]][:, columns]))
            impostor.append(m.score_samples(d.X[others][:, columns]))
        rates.append(equal_error_rate(np.concatenate(genuine), np.concatenate(impostor)))
    return float(np.mean(rates))


def forward_select(d: Data, start=PHASE1_FEATURES, min_gain: float = 0.01, log=print) -> list[str]:
    """Add the feature that lowers stranger_eer most, while it gains at least min_gain."""
    chosen = list(start)
    best = stranger_eer(d, chosen)
    log(f"start ({len(chosen)} features): EER {best:.1%}")
    candidates = [f for f in FEATURE_ORDER if f not in chosen]
    while candidates:
        trials = sorted((stranger_eer(d, chosen + [f]), f) for f in candidates)
        eer, feature = trials[0]
        if best - eer < min_gain:
            log(f"stop: {feature} would gain {best - eer:.1%}")
            break
        chosen.append(feature); candidates.remove(feature); best = eer
        log(f"+ {feature}: EER {eer:.1%}")
    return chosen


VARIANTS = (
    ("Isolation forest, all 30 features, contamination 0.1 (before D16)", isolation_forest(FEATURE_ORDER, 0.1)),
    ("Isolation forest, D16 features, contamination 0.2", isolation_forest()),
    ("KNN, Phase 1 baseline", knn()),
    ("KNN, scaled", knn(scaled=True)),
)


def report(d: Data, policies=DEFAULT_POLICIES) -> str:
    people = dict(zip(*np.unique(d.person, return_counts=True)))
    lines = [f"{len(d.X)} strokes from {len(people)} people in {len(_sessions_in_order(d))} sessions.", "",
             "| Verifier | Lock | Stranger accepted | Others accepted | Owner rejected | Handoffs caught "
             "| Swipes to catch (median, max) | Owner locked out (solo) |",
             "|---|---|---|---|---|---|---|---|"]
    for name, make in VARIANTS:
        far, frr = sessions(d, make)
        sfar = stranger(d, make)
        h, s = handoffs(d, make, policies), solo(d, make, policies)
        for p in policies:
            o = h["byPolicy"][p]
            det = o["detections"]
            caught = f"{len(det)} of {len(det) + o['never']}"
            speed = f"{np.median(det):g}, {max(det)}" if det else "-"
            locks, swipes = s[p]
            solo_text = f"1 per {swipes / locks:.0f} swipes" if locks else f"none in {swipes}"
            lines.append(f"| {name} | {p[0]} of {p[1]} | {sfar:.0%} | {far:.0%} | {frr:.0%} | {caught} "
                         f"| {speed} | {solo_text} |")
    return "\n".join(lines)


def _policy(text: str) -> tuple[int, int]:
    k, n = (int(v) for v in text.split(","))
    Window(k, n)  # validates
    return k, n


def main(argv: Optional[list[str]] = None) -> int:
    from .db import make_engine

    parser = argparse.ArgumentParser(description="Evaluate verifiers offline on recorded sessions (D16).")
    parser.add_argument("--policy", type=_policy, action="append", help="K,N; repeat (default 5,8 and 7,10)")
    parser.add_argument("--select-features", action="store_true",
                        help="also run forward feature selection from the 11 Phase 1 features")
    args = parser.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        parser.error("set DATABASE_URL, e.g. mysql+pymysql://user:password@127.0.0.1:3306/touchalytics")
    d = load(make_engine(url))
    if len(set(d.person.tolist())) < 3:
        parser.error("need strokes from at least 3 people")
    print(report(d, tuple(args.policy or DEFAULT_POLICIES)))
    if args.select_features:
        print("\nForward feature selection (stranger EER, whole sessions held out):")
        chosen = forward_select(d)
        print("Chosen:", ", ".join(chosen))
    return 0


if __name__ == "__main__":
    sys.exit(main())

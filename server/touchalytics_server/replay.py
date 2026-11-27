"""Evaluate the lock policy by replaying recorded sessions (Req 8.4.5, SDD 9.1, TC-CA-06).

Each /authenticate call is logged in auth_events with its session tag and sequence number. In
evaluation sessions it also carries a swiper label, which the debug screen switches when the
phone changes hands. This script runs those sessions through the same sliding window as the app
(AuthWindow.java) at several (K, N) settings and reports:

* impostor detection time: swipes from the first impostor stroke to the lock (median, maximum,
  and handoffs that never locked);
* false-lock rate: labelled sessions in which the genuine swiper was locked, over all labelled
  sessions.

The genuine swiper of a session is its first label; any other label is an impostor, and an
unlabelled result is the genuine swiper's, since clearing the label ends evaluation. These are
the same rules the service uses to exclude strokes from training (docs/decisions.md D13). A lock
simulates re-login: the window starts empty again, and an impostor who was locked out is not
replayed further until the genuine swiper returns. Sessions without labels are counted but not
scored, because nothing says who swiped.

    DATABASE_URL=mysql+pymysql://... python -m touchalytics_server.replay [--policy 5,8 ...] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from dataclasses import dataclass, field
from typing import Iterable, Optional

DEFAULT_POLICIES = ((5, 8), (3, 5), (7, 10))


class Window:
    """The last n results ordered by sequence; locks once when k are mismatches. Mirrors AuthWindow.java."""

    def __init__(self, k: int, n: int):
        if not 1 <= n <= 50 or not 1 <= k <= n:
            raise ValueError(f"need 1 <= K <= N <= 50, got K={k} N={n}")
        self.k, self.n = k, n
        self.results: dict[int, bool] = {}
        self.locked = False

    def add(self, sequence: int, match: bool) -> bool:
        """Returns True only for the result that locks."""
        if self.locked or sequence in self.results:
            return False
        self.results[sequence] = match
        while len(self.results) > self.n:
            del self.results[min(self.results)]
        if self.mismatches() >= self.k:
            self.locked = True
            return True
        return False

    def mismatches(self) -> int:
        return sum(1 for m in self.results.values() if not m)

    def describe(self) -> str:
        return "".join("M" if self.results[s] else "X" for s in sorted(self.results))


@dataclass
class PolicyResult:
    k: int
    n: int
    detection_times: list[int] = field(default_factory=list)
    never_locked: int = 0
    sessions: int = 0
    false_locked_sessions: int = 0
    false_locks: int = 0

    @property
    def handoffs(self) -> int:
        return len(self.detection_times) + self.never_locked

    @property
    def false_lock_rate(self) -> Optional[float]:
        return self.false_locked_sessions / self.sessions if self.sessions else None

    def as_dict(self) -> dict:
        times = self.detection_times
        return {
            "k": self.k, "n": self.n,
            "handoffs": self.handoffs,
            "detectionMedian": statistics.median(times) if times else None,
            "detectionMax": max(times) if times else None,
            "neverLocked": self.never_locked,
            "sessions": self.sessions,
            "falseLockedSessions": self.false_locked_sessions,
            "falseLocks": self.false_locks,
            "falseLockRate": self.false_lock_rate,
        }


def sessions_of(events: Iterable[dict]) -> dict[tuple, list[dict]]:
    """Group events by (session tag, claimed user), each in capture order."""
    grouped: dict[tuple, list[dict]] = {}
    for e in events:
        grouped.setdefault((e["session_tag"], e["claimed_user_id"]), []).append(e)
    for evs in grouped.values():
        evs.sort(key=lambda e: (e["client_sequence"] is None, e["client_sequence"] or 0, e["event_id"]))
    return grouped


def replay_session(events: list[dict], k: int, n: int) -> tuple[list[int], int, int]:
    """One labelled session at one policy.

    Returns (detection times, handoffs never locked, false locks).
    """
    genuine = next(e["swiper_label"] for e in events if e["swiper_label"])
    window = Window(k, n)
    detections: list[int] = []
    never = false_locks = 0
    impostor_swipes: Optional[int] = None  # counting since the handoff; None while genuine
    locked_out = False                     # the impostor was locked; skip until genuine returns
    for i, e in enumerate(events):
        impostor = (e["swiper_label"] or genuine) != genuine  # unlabelled: the owner (D13)
        if impostor and impostor_swipes is None and not locked_out:
            impostor_swipes = 0             # handoff
        if not impostor:
            if impostor_swipes is not None:
                never += 1                  # the impostor stretch ended unlocked
            impostor_swipes = None
            locked_out = False
        if locked_out:
            continue
        if impostor:
            impostor_swipes += 1
        sequence = e["client_sequence"] if e["client_sequence"] is not None else i
        if window.add(sequence, bool(e["matched"])):
            if impostor:
                detections.append(impostor_swipes)
                impostor_swipes = None
                locked_out = True
            else:
                false_locks += 1
            window = Window(k, n)           # re-login
    if impostor_swipes is not None:
        never += 1                          # the session ended with the impostor unlocked
    return detections, never, false_locks


def replay(events: Iterable[dict], policies: Iterable[tuple[int, int]] = DEFAULT_POLICIES) -> dict:
    grouped = sessions_of(events)
    labelled = {key: evs for key, evs in grouped.items() if any(e["swiper_label"] for e in evs)}
    results = []
    for k, n in policies:
        r = PolicyResult(k, n)
        for evs in labelled.values():
            detections, never, false_locks = replay_session(evs, k, n)
            r.detection_times += detections
            r.never_locked += never
            r.sessions += 1
            r.false_locks += false_locks
            r.false_locked_sessions += 1 if false_locks else 0
        results.append(r.as_dict())
    return {
        "sessions": len(grouped),
        "labelledSessions": len(labelled),
        "unlabelledSessions": len(grouped) - len(labelled),
        "events": sum(len(evs) for evs in labelled.values()),
        "policies": results,
    }


def _pct(value: Optional[float]) -> str:
    return "—" if value is None else f"{100 * value:.1f}%"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def render(report: dict, metrics: Optional[dict]) -> str:
    lines = ["# Lock-policy replay (Req 8.4.5)", ""]
    if metrics:
        lines += [
            f"Model version {metrics['version_id']} ({metrics['algorithm']}, {_count(metrics['user_count'], 'user')}): "
            f"accuracy {_pct(metrics['accuracy'])}, FAR {_pct(metrics['false_accept_rate'])}, "
            f"FRR {_pct(metrics['false_reject_rate'])}; Phase 1 baseline accuracy "
            f"{_pct(metrics['baseline_accuracy'])} (Section 7).", ""]
    lines += [
        f"{_count(report['labelledSessions'], 'labelled session')}, {_count(report['events'], 'result')} "
        f"({_count(report['unlabelledSessions'], 'unlabelled session')} not scored).", "",
        "| K of N | Handoffs | Detection median | Detection max | Never locked | False-lock rate |",
        "|---|---|---|---|---|---|",
    ]
    for p in report["policies"]:
        median = "—" if p["detectionMedian"] is None else f"{p['detectionMedian']:g} swipes"
        worst = "—" if p["detectionMax"] is None else f"{p['detectionMax']} swipes"
        lines.append(f"| {p['k']} of {p['n']} | {p['handoffs']} | {median} | {worst} | {p['neverLocked']} | "
                     f"{_pct(p['falseLockRate'])} ({p['falseLockedSessions']}/{p['sessions']}) |")
    return "\n".join(lines) + "\n"


def _policy(text: str) -> tuple[int, int]:
    try:
        k, n = (int(v) for v in text.split(","))
        Window(k, n)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected K,N with 1 <= K <= N <= 50: {text}") from exc
    return k, n


def main(argv: Optional[list[str]] = None) -> int:
    from . import repository
    from .db import make_engine

    parser = argparse.ArgumentParser(description="Replay recorded sessions through the lock policy.")
    parser.add_argument("--policy", type=_policy, action="append",
                        help="K,N to evaluate; repeat for several (default 5,8 3,5 7,10)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        parser.error("set DATABASE_URL, e.g. mysql+pymysql://user:password@127.0.0.1:3306/touchalytics")

    with make_engine(url).connect() as conn:
        events = repository.list_auth_events(conn)
        metrics = repository.current_metrics(conn)
    report = replay(events, args.policy or DEFAULT_POLICIES)
    if args.json:
        report["model"] = None if metrics is None else {
            k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in metrics.items()}
        json.dump(report, sys.stdout, indent=2)
        print()
    else:
        sys.stdout.write(render(report, metrics))
    return 0


if __name__ == "__main__":
    sys.exit(main())

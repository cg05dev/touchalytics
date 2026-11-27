"""The lock-policy replay (Req 8.4.5, TC-CA-06a) and its window (TC-CA-01), without MySQL."""
import json
import sys

import pytest

from contract import ROOT

sys.path.insert(0, str(ROOT / "server"))

from touchalytics_server.replay import Window, render, replay, replay_session  # noqa: E402

CASES = json.loads((ROOT / "android/app/src/test/resources/auth-window-cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_window_agrees_with_the_shared_cases(case):
    """The same cases AuthWindowTest.java checks, so the app and the replay cannot drift."""
    w = Window(case["k"], case["n"])
    lock_at = None
    for i, r in enumerate(case["results"], start=1):
        if w.add(i, r == "M"):
            assert lock_at is None, "the lock fires once"
            lock_at = i
        if str(i) in case["windowAt"]:
            assert w.describe() == case["windowAt"][str(i)], f"after {i}"
    assert lock_at == case["lockAt"]


def test_window_orders_by_sequence_and_drops_stale_results():
    w = Window(3, 3)
    w.add(5, False)
    w.add(3, True)
    w.add(4, False)
    assert w.describe() == "MXX"
    assert not w.add(2, False), "older than a full window"
    assert w.describe() == "MXX"


@pytest.mark.parametrize("k,n", [(0, 8), (9, 8), (1, 51)])
def test_window_rejects_impossible_policies(k, n):
    with pytest.raises(ValueError):
        Window(k, n)


def events(pattern: str, labels: str, tag: str = "s1", user: int = 12, start: int = 0) -> list[dict]:
    """pattern: M/X per result; labels: one letter per result (a = genuine owner)."""
    return [{"event_id": start + i, "claimed_user_id": user, "session_tag": tag, "client_sequence": i,
             "swiper_label": labels[i], "matched": pattern[i] == "M"} for i in range(len(pattern))]


HANDOFF = events("M" * 8 + "X" * 10, "a" * 8 + "b" * 10)


@pytest.mark.parametrize("k,n,expected", [(5, 8, 5), (3, 5, 3), (7, 10, 7)])
def test_handoff_detection_times_match_the_hand_computation(k, n, expected):
    """TC-CA-06(a): 8 genuine matches, then an impostor who always mismatches."""
    assert replay_session(HANDOFF, k, n) == ([expected], 0, 0)


def test_report_for_the_default_settings():
    report = replay(HANDOFF)
    by_policy = {(p["k"], p["n"]): p for p in report["policies"]}
    assert set(by_policy) == {(5, 8), (3, 5), (7, 10)}
    assert by_policy[(5, 8)]["detectionMedian"] == 5
    assert by_policy[(5, 8)]["falseLockRate"] == 0
    assert report["labelledSessions"] == 1


def test_an_impostor_who_sometimes_matches_takes_longer():
    session = events("MMMMMMMM" + "XMXXMXXX", "a" * 8 + "b" * 8)
    assert replay_session(session, 5, 8) == ([7], 0, 0)  # 5th X arrives on the 7th impostor swipe


def test_a_short_impostor_stretch_that_never_locks():
    session = events("MMMMMMMM" + "XXX" + "MMMM", "a" * 8 + "bbb" + "aaaa")
    assert replay_session(session, 5, 8) == ([], 1, 0)


def test_a_session_that_ends_during_an_unlocked_impostor_stretch_counts_as_never_locked():
    assert replay_session(events("MMMMXX", "aaaabb"), 5, 8) == ([], 1, 0)


def test_genuine_locks_are_false_locks_and_start_a_fresh_window():
    session = events("XXXXX" + "MMM" + "XXXXX", "a" * 13)
    detections, never, false_locks = replay_session(session, 5, 8)
    assert (detections, never, false_locks) == ([], 0, 2)
    report = replay(session, [(5, 8)])
    assert report["policies"][0]["falseLockRate"] == 1.0


def test_the_window_carries_genuine_results_into_the_handoff():
    """The impostor inherits a window with the owner's mismatches in it, as on the phone."""
    session = events("MMMMMMXX" + "XXXX", "a" * 8 + "bbbb")
    assert replay_session(session, 5, 8) == ([3], 0, 0)


def test_after_a_lock_the_impostor_is_not_replayed_until_the_owner_returns():
    session = events("MMMM" + "XXXXX" + "XXX" + "MMMM" + "XXXXX", "aaaa" + "bbbbb" + "bbb" + "aaaa" + "ccccc")
    assert replay_session(session, 5, 8) == ([5, 5], 0, 0)


def test_unlabelled_sessions_are_counted_but_not_scored():
    report = replay(events("XXXXX", [None] * 5, tag="plain") + HANDOFF)
    assert report["sessions"] == 2 and report["labelledSessions"] == 1 and report["unlabelledSessions"] == 1
    assert report["policies"][0]["sessions"] == 1


def test_an_unlabelled_event_is_the_owners():
    """D13: clearing the label ends evaluation, so the owner is swiping again."""
    labels = ["a"] * 8 + ["b"] + [None] * 4
    # b's one mismatch ends unlocked; the owner's 4 mismatches then complete 5 of 8: a false lock.
    assert replay_session(events("M" * 8 + "XXXXX", labels), 5, 8) == ([], 1, 1)


def test_sessions_are_replayed_in_capture_order_whatever_the_row_order():
    shuffled = list(reversed(HANDOFF))
    assert replay(shuffled)["policies"][0]["detectionMedian"] == 5


def test_render_reports_every_policy_beside_the_model_metrics():
    text = render(replay(HANDOFF), {
        "version_id": 3, "algorithm": "isolation-forest", "user_count": 4, "accuracy": 0.91,
        "false_accept_rate": 0.05, "false_reject_rate": 0.13, "baseline_accuracy": 0.8})
    assert "Model version 3 (isolation-forest, 4 users)" in text and "accuracy 91.0%" in text
    assert "1 labelled session, 18 results (0 unlabelled sessions not scored)" in text
    for row in ("| 5 of 8 |", "| 3 of 5 |", "| 7 of 10 |"):
        assert row in text
    assert "| 5 of 8 | 1 | 5 swipes | 5 swipes | 0 | 0.0% (0/1) |" in text

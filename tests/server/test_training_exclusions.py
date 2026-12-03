"""D13: another swiper's strokes and a locked session's strokes are kept but not trained on or counted."""
import uuid

import pytest

from conftest import START_TIME, USE_CASES, add_strokes, assert_error, conforms, make_stroke, query, register

from touchalytics_server import trainer

TAG = "session-1"


def upload(client, user_id, i, label=None, tag=TAG, **extra):
    extra.setdefault("useCase", USE_CASES[i % len(USE_CASES)])  # spread over the use cases, as D14 requires
    body = make_stroke(startTime=START_TIME + 1000 * i, endTime=START_TIME + 1000 * i + 40, **extra)
    if tag is not None:
        body["sessionTag"] = tag
    if label is not None:
        body["swiperLabel"] = label
    r = client.post(f"/users/{user_id}/strokes", json=body)
    assert r.status_code == 201, r.get_json()
    return body["clientStrokeId"]


def reasons(sql, user_id):
    return [r[0] for r in query(sql, "SELECT excluded_reason FROM strokes WHERE user_id = %s ORDER BY stroke_id",
                                (user_id,))]


def count(client, user_id):
    return client.get(f"/users/{user_id}/count").get_json()["count"]


def verified(client, user_id, i, label=None, **kw):
    return upload(client, user_id, i, label, captureMode="verification", **kw)


def report(client, user_id, **overrides):
    body = {"clientLockId": str(uuid.uuid4()), "sessionTag": TAG, "k": 5, "n": 8,
            "lockedAt": START_TIME + 60_000, **overrides}
    return client.post(f"/users/{user_id}/locks", json=body), body


# ---------------------------------------------------------------- other swiper

def test_the_first_label_of_a_session_is_its_owner(client, sql):
    register(client, 12)
    for i, label in enumerate(["amy", "amy", "bob", None, "amy", "cat"]):
        upload(client, 12, i, label)
    assert reasons(sql, 12) == [None, None, "other-swiper", None, None, "other-swiper"]
    assert count(client, 12) == 4


def test_each_session_has_its_own_owner(client, sql):
    register(client, 12)
    upload(client, 12, 0, "amy", tag="s1")
    upload(client, 12, 1, "bob", tag="s2")   # first label of s2: its owner
    upload(client, 12, 2, "amy", tag="s2")
    assert reasons(sql, 12) == [None, None, "other-swiper"]


def test_sessions_of_different_users_do_not_mix(client, sql):
    register(client, 12)
    register(client, 13)
    upload(client, 12, 0, "amy")
    upload(client, 13, 1, "bob")              # same tag, other user: bob owns user 13's session
    assert reasons(sql, 13) == [None]


def test_strokes_without_a_session_or_label_are_never_excluded(client, sql):
    register(client, 12)
    upload(client, 12, 0, "amy")
    upload(client, 12, 1, "bob", tag=None)    # no session: nothing to compare with
    upload(client, 12, 2)
    assert reasons(sql, 12) == [None, None, None]


def test_the_owner_is_the_first_label_stored_whatever_the_device_clock_says(client, sql):
    register(client, 12)
    for i, label in [(100, "amy"), (5, "bob"), (6, "amy")]:   # the clock jumped back after amy's first
        upload(client, 12, i, label)
    assert reasons(sql, 12) == [None, "other-swiper", None]


def test_a_put_keeps_the_stored_session_and_exclusion(client, sql):
    register(client, 12)
    upload(client, 12, 0, "amy")
    cid = upload(client, 12, 1, "bob")
    sid = query(sql, "SELECT stroke_id FROM strokes WHERE client_stroke_id = %s", (cid,))[0][0]
    r = client.put(f"/strokes/{sid}", json=make_stroke(clientStrokeId=cid, sessionTag="other", swiperLabel="amy"))
    assert r.status_code == 200
    assert query(sql, "SELECT session_tag, swiper_label, excluded_reason FROM strokes WHERE stroke_id = %s",
                 (sid,)) == [(TAG, "bob", "other-swiper")]


def test_listing_shows_the_reason(client):
    register(client, 12)
    upload(client, 12, 0, "amy")
    upload(client, 12, 1, "bob")
    r = client.get("/users/12/strokes")
    body = conforms(r, "/users/{userId}/strokes", "get")
    assert [s["excludedReason"] for s in body["strokes"]] == [None, "other-swiper"]


@pytest.mark.parametrize("field,value", [("swiperLabel", None), ("swiperLabel", ""), ("sessionTag", "x" * 65),
                                         ("sessionTag", None), ("swiperLabel", 7),
                                         ("captureMode", None), ("captureMode", "locked")])
def test_bad_session_fields_are_rejected(client, field, value):
    register(client, 12)
    r = client.post("/users/12/strokes", json=make_stroke(**{field: value}))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", field)


# ---------------------------------------------------------------- locked session

def test_a_lock_excludes_every_verification_stroke_of_its_session(client, sql):
    """Not only the window: 12 strokes at (5, 8) include evicted, unanswered and in-flight ones."""
    register(client, 12)
    for i in range(3):
        upload(client, 12, i, captureMode="enrollment")
    for i in range(3, 15):
        verified(client, 12, i)
    r, _ = report(client, 12)
    assert r.status_code == 201
    result = conforms(r, "/users/{userId}/locks", "post")
    assert result["excludedStrokes"] == 12
    assert reasons(sql, 12) == [None] * 3 + ["locked-session"] * 12
    assert count(client, 12) == 3
    assert query(sql, "SELECT user_id, session_tag, policy_k, policy_n FROM session_locks") == [(12, TAG, 5, 8)]
    assert query(sql, "SELECT COUNT(*) FROM strokes WHERE lock_id = %s", (result["lockId"],)) == [(12,)]


def test_a_lock_leaves_other_sessions_users_and_unmarked_strokes_alone(client, sql):
    register(client, 12)
    register(client, 13)
    verified(client, 12, 0, tag="earlier")
    verified(client, 12, 1, tag=None)
    upload(client, 12, 2)                     # no capture mode
    verified(client, 12, 3)
    verified(client, 13, 4)                   # same tag, other user
    r, _ = report(client, 12)
    assert r.get_json()["excludedStrokes"] == 1
    assert reasons(sql, 12) == [None, None, None, "locked-session"]
    assert reasons(sql, 13) == [None]


def test_a_lock_leaves_labelled_strokes_alone(client, sql):
    """An evaluation recorded earlier in the session keeps its data: those swipers are known."""
    register(client, 12)
    verified(client, 12, 0, "amy")
    verified(client, 12, 1, "bob")
    verified(client, 12, 2)
    r, _ = report(client, 12)
    assert r.get_json()["excludedStrokes"] == 1
    assert reasons(sql, 12) == [None, "other-swiper", "locked-session"]


def test_a_lock_never_takes_an_enrolled_user_back_to_enrollment(client):
    """Req 8.4.3.3: enrolled and verified in one login session, then locked."""
    register(client, 12)
    for i in range(50):
        upload(client, 12, i, captureMode="enrollment")
    for i in range(50, 58):
        verified(client, 12, i)
    report(client, 12)
    assert count(client, 12) == 50


def test_a_repeated_report_changes_nothing(client, sql):
    register(client, 12)
    verified(client, 12, 0)
    first, body = report(client, 12)
    verified(client, 12, 1)
    again = client.post("/users/12/locks", json=body)
    assert again.status_code == 200
    assert conforms(again, "/users/{userId}/locks", "post") == {"lockId": first.get_json()["lockId"],
                                                                "excludedStrokes": 0}
    assert reasons(sql, 12) == ["locked-session", None]


def test_a_session_without_strokes_can_lock(client):
    register(client, 12)
    r, _ = report(client, 12)
    assert (r.status_code, r.get_json()["excludedStrokes"]) == (201, 0)


def test_a_lock_id_cannot_be_reused_by_another_user(client):
    register(client, 12)
    register(client, 13)
    _, body = report(client, 12)
    r = client.post("/users/13/locks", json=body)
    assert_error(r, "/users/{userId}/locks", "post", 400, "VALIDATION_ERROR", "clientLockId")


def test_a_lock_for_an_unknown_user_is_404(client):
    r, _ = report(client, 99)
    assert_error(r, "/users/{userId}/locks", "post", 404, "NOT_FOUND")


@pytest.mark.parametrize("overrides,field", [
    ({"k": 9, "n": 8}, "n"),
    ({"k": 0}, "k"),
    ({"n": 51}, "n"),
    ({"clientLockId": "not-a-uuid"}, "clientLockId"),
    ({"sessionTag": ""}, "sessionTag"),
    ({"lockedAt": -1}, "lockedAt"),
])
def test_bad_lock_reports_are_rejected_and_write_nothing(client, sql, overrides, field):
    register(client, 12)
    r, _ = report(client, 12, **overrides)
    assert_error(r, "/users/{userId}/locks", "post", 400, "VALIDATION_ERROR", field)
    assert query(sql, "SELECT COUNT(*) FROM session_locks") == [(0,)]


def test_deleting_a_user_removes_their_locks(client, sql):
    register(client, 12)
    verified(client, 12, 0)
    report(client, 12)
    query(sql, "DELETE FROM users WHERE user_id = 12")
    assert query(sql, "SELECT COUNT(*) FROM session_locks") == [(0,)]


# ---------------------------------------------------------------- training

def test_the_trainer_skips_excluded_strokes(client, engine, sql):
    register(client, 12)
    add_strokes(client, 12, 50)
    for i in range(50, 53):
        upload(client, 12, i, "amy")
    other = [upload(client, 12, i, "bob") for i in range(53, 56)]
    for i in range(56, 60):
        verified(client, 12, i, tag="s2")
    report(client, 12, sessionTag="s2")
    ds = trainer.load_dataset(engine, enroll_min=50)
    assert len(ds.stroke_ids) == 53  # every usable stroke trains
    assert ds.excluded_rows == {"legacy": 0, "incomplete": 0, "otherSwiper": len(other), "lockedSession": 4}
    assert count(client, 12) == 50  # 27 news and 26 swipe-game each count 25 (D14)

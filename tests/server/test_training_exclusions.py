"""D13: another swiper's strokes and a locked window's strokes are kept but not trained on or counted."""
import uuid

import pytest

from conftest import START_TIME, add_strokes, assert_error, conforms, make_stroke, query, register

from touchalytics_server import trainer

TAG = "session-1"


def upload(client, user_id, i, label=None, tag=TAG, **extra):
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


def report(client, user_id, ids, **overrides):
    body = {"clientLockId": str(uuid.uuid4()), "sessionTag": TAG, "k": 5, "n": 8,
            "lockedAt": START_TIME + 60_000, "clientStrokeIds": ids, **overrides}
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


def test_listing_shows_the_reason(client):
    register(client, 12)
    upload(client, 12, 0, "amy")
    upload(client, 12, 1, "bob")
    r = client.get("/users/12/strokes")
    body = conforms(r, "/users/{userId}/strokes", "get")
    assert [s["excludedReason"] for s in body["strokes"]] == [None, "other-swiper"]


@pytest.mark.parametrize("field,value", [("swiperLabel", None), ("swiperLabel", ""), ("sessionTag", "x" * 65),
                                         ("sessionTag", None), ("swiperLabel", 7)])
def test_bad_session_fields_are_rejected(client, field, value):
    register(client, 12)
    r = client.post("/users/12/strokes", json=make_stroke(**{field: value}))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", field)


# ---------------------------------------------------------------- locked window

def test_a_lock_excludes_its_window_and_lowers_the_count(client, sql):
    register(client, 12)
    ids = [upload(client, 12, i) for i in range(10)]
    r, body = report(client, 12, ids[2:10])
    assert r.status_code == 201
    result = conforms(r, "/users/{userId}/locks", "post")
    assert result["excludedStrokes"] == 8
    assert reasons(sql, 12) == [None, None] + ["locked-window"] * 8
    assert count(client, 12) == 2
    lock = query(sql, "SELECT user_id, session_tag, policy_k, policy_n FROM session_locks")
    assert lock == [(12, TAG, 5, 8)]
    linked = query(sql, "SELECT COUNT(*) FROM strokes WHERE lock_id = %s", (result["lockId"],))
    assert linked == [(8,)]


def test_a_repeated_report_changes_nothing(client, sql):
    register(client, 12)
    ids = [upload(client, 12, i) for i in range(3)]
    first, body = report(client, 12, ids[:2])
    again = client.post("/users/12/locks", json={**body, "clientStrokeIds": ids})
    assert again.status_code == 200
    assert conforms(again, "/users/{userId}/locks", "post") == {"lockId": first.get_json()["lockId"],
                                                                "excludedStrokes": 0}
    assert reasons(sql, 12) == ["locked-window", "locked-window", None]


def test_unknown_and_other_users_strokes_are_ignored(client, sql):
    register(client, 12)
    register(client, 13)
    mine = upload(client, 12, 0)
    theirs = upload(client, 13, 1)
    r, _ = report(client, 12, [mine, theirs, str(uuid.uuid4())])
    assert r.get_json()["excludedStrokes"] == 1
    assert reasons(sql, 13) == [None]


def test_an_other_swiper_stroke_keeps_its_reason_inside_a_lock(client, sql):
    register(client, 12)
    a = upload(client, 12, 0, "amy")
    b = upload(client, 12, 1, "bob")
    r, _ = report(client, 12, [a, b])
    assert r.get_json()["excludedStrokes"] == 2
    assert reasons(sql, 12) == ["locked-window", "other-swiper"]


def test_a_lock_id_cannot_be_reused_by_another_user(client):
    register(client, 12)
    register(client, 13)
    ids = [upload(client, 12, 0)]
    _, body = report(client, 12, ids)
    r = client.post("/users/13/locks", json=body)
    assert_error(r, "/users/{userId}/locks", "post", 400, "VALIDATION_ERROR", "clientLockId")


def test_a_lock_for_an_unknown_user_is_404(client):
    r, _ = report(client, 99, [str(uuid.uuid4())])
    assert_error(r, "/users/{userId}/locks", "post", 404, "NOT_FOUND")


@pytest.mark.parametrize("overrides,field", [
    ({"k": 9, "n": 8}, "n"),
    ({"k": 0}, "k"),
    ({"n": 51}, "n"),
    ({"clientStrokeIds": []}, "clientStrokeIds"),
    ({"clientStrokeIds": [str(uuid.uuid4())] * 2}, "clientStrokeIds"),
    ({"clientStrokeIds": [str(uuid.uuid4()) for _ in range(51)]}, "clientStrokeIds"),
    ({"clientStrokeIds": ["not-a-uuid"]}, "clientStrokeIds.0"),
    ({"sessionTag": ""}, "sessionTag"),
    ({"lockedAt": -1}, "lockedAt"),
])
def test_bad_lock_reports_are_rejected_and_write_nothing(client, sql, overrides, field):
    register(client, 12)
    r, _ = report(client, 12, [str(uuid.uuid4())], **overrides)
    assert_error(r, "/users/{userId}/locks", "post", 400, "VALIDATION_ERROR", field)
    assert query(sql, "SELECT COUNT(*) FROM session_locks") == [(0,)]


def test_deleting_a_user_removes_their_locks(client, sql):
    register(client, 12)
    report(client, 12, [upload(client, 12, 0)])
    query(sql, "DELETE FROM users WHERE user_id = 12")
    assert query(sql, "SELECT COUNT(*) FROM session_locks") == [(0,)]


# ---------------------------------------------------------------- training

def test_the_trainer_skips_excluded_strokes(client, engine, sql):
    register(client, 12)
    add_strokes(client, 12, 50)
    for i in range(50, 53):
        upload(client, 12, i, "amy")
    other = [upload(client, 12, i, "bob") for i in range(53, 56)]
    locked = [upload(client, 12, i, "amy") for i in range(56, 60)]
    report(client, 12, locked)
    ds = trainer.load_dataset(engine, enroll_min=50)
    assert len(ds.stroke_ids) == 53
    assert ds.excluded_rows == {"legacy": 0, "incomplete": 0, "otherSwiper": len(other), "lockedWindow": 4}
    assert count(client, 12) == 53

"""Endpoint tests against MySQL 8.4 (TC-API-01..10, TC-DB-04, TC-DB-05, TC-SC-02).

Every response, success or error, is also checked against the schema api/openapi.yaml declares
for that path, method and status, so the service cannot drift from the contract.
"""
from __future__ import annotations

import concurrent.futures

import pytest
from jsonschema import Draft202012Validator

from conftest import (
    EXAMPLE_FEATURES, START_TIME, add_legacy_stroke, add_strokes, count_rows, make_stroke, query,
    register, table_counts,
)
from contract import load_openapi
from touchalytics_server import ENROLL_MIN

SPEC = load_openapi()


def _resolve(node: dict) -> dict:
    while "$ref" in node and node["$ref"].startswith("#/components/responses/"):
        node = SPEC["components"]["responses"][node["$ref"].rsplit("/", 1)[1]]
    return node


def conforms(response, path: str, method: str):
    """Assert the response matches the contract and return its JSON body."""
    responses = SPEC["paths"][path][method]["responses"]
    status = str(response.status_code)
    assert status in responses, f"{method.upper()} {path} returned undeclared status {status}"
    schema = _resolve(responses[status])["content"]["application/json"]["schema"]
    body = response.get_json()
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(body)
    return body


def assert_error(response, path, method, status, code, field=None):
    assert response.status_code == status, response.get_json()
    body = conforms(response, path, method)
    assert body["error"] == code
    if field is not None:
        assert body.get("field") == field
    return body


# ---------------------------------------------------------------- health

def test_health_reports_database_and_no_model(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert conforms(r, "/health", "get") == {"status": "ok", "database": "ok", "modelVersion": None}


# ---------------------------------------------------------------- TC-API-01: registration

def test_register_new_then_existing_user(client, sql):
    first = client.post("/users", json={"userId": 12})
    assert first.status_code == 201
    created = conforms(first, "/users", "post")
    assert created["userId"] == 12 and created["registeredAt"].endswith("Z")

    again = client.post("/users", json={"userId": 12})
    assert again.status_code == 200
    assert conforms(again, "/users", "post") == created  # same registration time: nothing rewritten
    assert count_rows(sql, "users") == 1


@pytest.mark.parametrize("payload, field", [
    ({"userId": 0}, "userId"), ({"userId": -1}, "userId"), ({"userId": "12"}, "userId"),
    ({}, "userId"), ({"userId": 12, "name": "x"}, "name"),
])
def test_register_rejects_bad_ids(client, sql, payload, field):
    assert_error(client.post("/users", json=payload), "/users", "post", 400, "VALIDATION_ERROR", field)
    assert count_rows(sql, "users") == 0


def test_register_rejects_non_json_body(client, sql):
    r = client.post("/users", data="userId=12", content_type="application/x-www-form-urlencoded")
    assert_error(r, "/users", "post", 400, "VALIDATION_ERROR", "body")


def test_concurrent_registration_creates_one_user(app, sql):
    def call(_):
        return app.test_client().post("/users", json={"userId": 77}).status_code

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(call, range(8)))
    assert statuses.count(201) == 1 and statuses.count(200) == 7
    assert count_rows(sql, "users") == 1


# ---------------------------------------------------------------- TC-API-02 / TC-SC-02: count

def test_count_unknown_user_is_404(client):
    assert_error(client.get("/users/999/count"), "/users/{userId}/count", "get", 404, "NOT_FOUND")


def test_count_includes_only_phase2_strokes(client, sql):
    register(client, 12)
    add_legacy_stroke(sql, 12, "phase1/12/a")
    add_legacy_stroke(sql, 12, "phase1/12/b")
    add_strokes(client, 12, 3)
    r = client.get("/users/12/count")
    assert conforms(r, "/users/{userId}/count", "get") == {"userId": 12, "count": 3, "required": ENROLL_MIN}


def test_count_reaches_enrollment_threshold(client):
    """TC-SC-02: the count the app switches modes on reaches `required` at stroke 50."""
    register(client, 5)
    add_strokes(client, 5, ENROLL_MIN - 1)
    assert client.get("/users/5/count").get_json()["count"] == ENROLL_MIN - 1
    add_strokes(client, 5, 1)
    body = client.get("/users/5/count").get_json()
    assert body["count"] == body["required"] == ENROLL_MIN


# ---------------------------------------------------------------- TC-API-03 / TC-DB-04: insert

def test_insert_stores_stroke_and_points(client, sql):
    register(client, 12)
    stroke = make_stroke()
    r = client.post("/users/12/strokes", json=stroke)
    assert r.status_code == 201
    created = conforms(r, "/users/{userId}/strokes", "post")
    assert created["clientStrokeId"] == stroke["clientStrokeId"]

    (row,) = query(sql, "SELECT user_id, use_case, started_at, ended_at, device_model, is_legacy, "
                        "start_x, phone_orientation, deviation_50 FROM strokes WHERE stroke_id = %s",
                   (created["strokeId"],))
    assert row[:2] == (12, "swipe-game")
    assert row[2].isoformat(timespec="milliseconds") == "2026-10-26T16:00:00.000"
    assert row[3].isoformat(timespec="milliseconds") == "2026-10-26T16:00:00.040"
    assert row[4:6] == ("Pixel 7", 0)
    assert row[6] == EXAMPLE_FEATURES["startX"] and row[7] == 0
    assert row[8] == pytest.approx(EXAMPLE_FEATURES["deviation50"], rel=1e-15)

    points = query(sql, "SELECT seq, x, y, t FROM touch_points WHERE stroke_id = %s ORDER BY seq",
                   (created["strokeId"],))
    assert [p[0] for p in points] == [0, 1, 2, 3]
    assert [(p[1], p[2], p[3]) for p in points] == [(p["x"], p["y"], p["t"]) for p in stroke["points"]]


def test_insert_without_device_model(client, sql):
    register(client, 12)
    stroke = make_stroke()
    del stroke["deviceModel"]
    assert client.post("/users/12/strokes", json=stroke).status_code == 201
    assert query(sql, "SELECT device_model FROM strokes") == [(None,)]


def test_insert_for_unknown_user_is_404_and_writes_nothing(client, sql):
    before = table_counts(sql)
    r = client.post("/users/404/strokes", json=make_stroke())
    assert_error(r, "/users/{userId}/strokes", "post", 404, "NOT_FOUND")
    assert table_counts(sql) == before


def test_insert_with_unregistered_use_case_is_400(client, sql):
    register(client, 12)
    r = client.post("/users/12/strokes", json=make_stroke(useCase="chess"))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", "useCase")
    assert count_rows(sql, "strokes") == 0


def _features(**changes):
    f = dict(EXAMPLE_FEATURES)
    f.update(changes)
    return f


@pytest.mark.parametrize("change, field", [
    ({"features": {k: v for k, v in EXAMPLE_FEATURES.items() if k != "phoneOrientation"}},
     "features.phoneOrientation"),                                       # (a) missing feature
    ({"features": _features(startX="abc")}, "features.startX"),         # (b) string
    ({"features": _features(startX="NaN")}, "features.startX"),         # (c) NaN as a string
    ({"features": _features(pressure2=0.5)}, "features.pressure2"),     # (d) unknown feature
    ({"useCase": "Chess!"}, "useCase"),                                  # (e) bad use case
    ({"points": make_stroke()["points"][:3]}, "points"),                 # (f) too few points
    ({"endTime": START_TIME - 1}, "endTime"),                            # (g) ends before it starts
    ({"features": [0.0] * 30}, "features"),                              # (h) array, not object
    ({"clientStrokeId": "not-a-uuid"}, "clientStrokeId"),                # (i) bad idempotency key
])
def test_invalid_payloads_are_rejected_before_sql(client, sql, change, field):
    """TC-API-03: 400 naming the field, and no row in any table changes (Req 6.4.2.1)."""
    register(client, 12)
    before = table_counts(sql)
    r = client.post("/users/12/strokes", json=make_stroke(**change))
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", field)
    assert table_counts(sql) == before


def test_non_finite_number_literal_is_rejected(client, sql):
    register(client, 12)
    raw = client.application.json.dumps(make_stroke()).replace('"startX": 100.0', '"startX": NaN')
    r = client.post("/users/12/strokes", data=raw, content_type="application/json")
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", "features.startX")
    assert count_rows(sql, "strokes") == 0


def test_oversized_body_is_rejected(client, sql):
    register(client, 12)
    r = client.post("/users/12/strokes", data=b"{" + b" " * (5 * 1024 * 1024) + b"}",
                    content_type="application/json")
    assert r.status_code == 413 and r.get_json()["error"] == "VALIDATION_ERROR"


def test_maximum_point_count_is_stored(client, sql):
    register(client, 12)
    points = [{"x": float(i), "y": float(i), "t": float(i), "pressure": 0.5, "size": 0.1,
               "orientation": 0.0} for i in range(10_000)]
    r = client.post("/users/12/strokes", json=make_stroke(points=points))
    assert r.status_code == 201
    assert count_rows(sql, "touch_points") == 10_000


# ---------------------------------------------------------------- TC-API-04 / TC-DB-05: idempotency

def test_resending_a_stroke_returns_the_existing_id(client, sql):
    register(client, 12)
    stroke = make_stroke()
    first = client.post("/users/12/strokes", json=stroke)
    again = client.post("/users/12/strokes", json=stroke)
    assert first.status_code == 201 and again.status_code == 200
    assert conforms(again, "/users/{userId}/strokes", "post") == first.get_json()
    assert count_rows(sql, "strokes") == 1 and count_rows(sql, "touch_points") == 4


def test_uppercase_client_id_is_the_same_key(client, sql):
    register(client, 12)
    stroke = make_stroke()
    client.post("/users/12/strokes", json=stroke)
    again = client.post("/users/12/strokes", json={**stroke, "clientStrokeId": stroke["clientStrokeId"].upper()})
    assert again.status_code == 200 and count_rows(sql, "strokes") == 1


def test_concurrent_retries_store_one_stroke(app, sql):
    """The app's queue may retry while the first upload is still in flight (Req 4.4.4.2)."""
    app.test_client().post("/users", json={"userId": 12})
    stroke = make_stroke()

    def call(_):
        r = app.test_client().post("/users/12/strokes", json=stroke)
        return r.status_code, r.get_json()["strokeId"]

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(call, range(8)))
    assert sorted(s for s, _ in results) == [200] * 7 + [201]
    assert len({sid for _, sid in results}) == 1
    assert count_rows(sql, "strokes") == 1 and count_rows(sql, "touch_points") == 4


def test_client_id_of_another_user_is_rejected(client, sql):
    register(client, 12)
    register(client, 13)
    stroke = make_stroke()
    client.post("/users/12/strokes", json=stroke)
    r = client.post("/users/13/strokes", json=stroke)
    assert_error(r, "/users/{userId}/strokes", "post", 400, "VALIDATION_ERROR", "clientStrokeId")
    assert query(sql, "SELECT user_id FROM strokes") == [(12,)]


# ---------------------------------------------------------------- TC-API-05: list strokes

def test_list_filters_and_orders(client, sql):
    register(client, 12)
    register(client, 13)
    news = add_strokes(client, 12, 2, "news")
    game = add_strokes(client, 12, 1, "swipe-game")
    add_strokes(client, 13, 1, "news")
    add_legacy_stroke(sql, 12, "phase1/12/a")
    path = "/users/{userId}/strokes"

    every = conforms(client.get("/users/12/strokes"), path, "get")
    # news[0] and game[0] start at the same time, so the stroke ID breaks the tie.
    assert [s["strokeId"] for s in every["strokes"]] == [news[0], game[0], news[1]]
    assert all(not s["isLegacy"] and "points" not in s for s in every["strokes"])
    starts = [s["startTime"] for s in every["strokes"]]
    assert starts == sorted(starts)

    only_news = conforms(client.get("/users/12/strokes?useCase=news"), path, "get")
    assert [s["strokeId"] for s in only_news["strokes"]] == news

    with_legacy = conforms(client.get("/users/12/strokes?includeLegacy=true"), path, "get")
    legacy = [s for s in with_legacy["strokes"] if s["isLegacy"]]
    assert len(with_legacy["strokes"]) == 4 and len(legacy) == 1
    assert legacy[0]["clientStrokeId"] is None and legacy[0]["features"]["deviation50"] is None
    assert legacy[0]["startTime"] < starts[0]  # oldest first


def test_list_round_trips_features_and_points(client, sql):
    register(client, 12)
    stroke = make_stroke()
    client.post("/users/12/strokes", json=stroke)
    body = conforms(client.get("/users/12/strokes?includePoints=true"), "/users/{userId}/strokes", "get")
    (record,) = body["strokes"]
    assert list(record["features"]) == list(EXAMPLE_FEATURES)  # contract order
    assert record["features"] == EXAMPLE_FEATURES               # DOUBLE columns are exact
    assert isinstance(record["features"]["phoneOrientation"], int)
    assert (record["startTime"], record["endTime"]) == (stroke["startTime"], stroke["endTime"])
    assert record["clientStrokeId"] == stroke["clientStrokeId"] and record["deviceModel"] == "Pixel 7"
    for got, sent in zip(record["points"], stroke["points"], strict=True):
        assert got == pytest.approx(sent, rel=1e-6)  # FLOAT columns hold 7 significant digits


def test_list_empty_and_unknown(client):
    register(client, 12)
    assert client.get("/users/12/strokes").get_json() == {"userId": 12, "strokes": []}
    assert_error(client.get("/users/404/strokes"), "/users/{userId}/strokes", "get", 404, "NOT_FOUND")


@pytest.mark.parametrize("query_string, field", [
    ("useCase=NEWS", "useCase"), ("useCase=chess", "useCase"),
    ("includeLegacy=yes", "includeLegacy"), ("includePoints=1", "includePoints"),
])
def test_list_rejects_bad_query_values(client, query_string, field):
    register(client, 12)
    r = client.get(f"/users/12/strokes?{query_string}")
    assert_error(r, "/users/{userId}/strokes", "get", 400, "VALIDATION_ERROR", field)


# ---------------------------------------------------------------- TC-API-06: update

def test_update_replaces_features_and_points(client, sql):
    register(client, 12)
    stroke = make_stroke()
    sid = client.post("/users/12/strokes", json=stroke).get_json()["strokeId"]
    new_points = stroke["points"] + [{"x": 260.0, "y": 410.0, "t": 50.0, "pressure": 0.6,
                                      "size": 0.1, "orientation": 0.3}]
    updated = {**stroke, "features": _features(startX=101.5), "points": new_points, "useCase": "news"}
    r = client.put(f"/strokes/{sid}", json=updated)
    assert r.status_code == 200
    assert conforms(r, "/strokes/{strokeId}", "put") == {"strokeId": sid, "clientStrokeId": stroke["clientStrokeId"]}
    assert query(sql, "SELECT start_x, use_case FROM strokes WHERE stroke_id = %s", (sid,)) == [(101.5, "news")]
    assert count_rows(sql, "touch_points") == 5
    assert count_rows(sql, "strokes") == 1


def test_update_unknown_stroke_is_404(client):
    r = client.put("/strokes/999999", json=make_stroke())
    assert_error(r, "/strokes/{strokeId}", "put", 404, "NOT_FOUND")


def test_update_legacy_stroke_is_409(client, sql):
    """D4: legacy rows have no points to recompute from."""
    register(client, 12)
    sid = add_legacy_stroke(sql, 12, "phase1/12/a")
    r = client.put(f"/strokes/{sid}", json=make_stroke())
    assert_error(r, "/strokes/{strokeId}", "put", 409, "CONFLICT")
    assert query(sql, "SELECT deviation_50 FROM strokes WHERE stroke_id = %s", (sid,)) == [(None,)]


def test_update_with_other_client_id_is_409(client, sql):
    register(client, 12)
    sid = client.post("/users/12/strokes", json=make_stroke()).get_json()["strokeId"]
    r = client.put(f"/strokes/{sid}", json=make_stroke(features=_features(startX=1.0)))
    assert_error(r, "/strokes/{strokeId}", "put", 409, "CONFLICT", "clientStrokeId")
    assert query(sql, "SELECT start_x FROM strokes") == [(EXAMPLE_FEATURES["startX"],)]


def test_invalid_update_changes_nothing(client, sql):
    register(client, 12)
    stroke = make_stroke()
    sid = client.post("/users/12/strokes", json=stroke).get_json()["strokeId"]
    r = client.put(f"/strokes/{sid}", json={**stroke, "points": stroke["points"][:2]})
    assert_error(r, "/strokes/{strokeId}", "put", 400, "VALIDATION_ERROR", "points")
    assert count_rows(sql, "touch_points") == 4


# ---------------------------------------------------------------- TC-API-07: rollback on failure

def test_failure_mid_insert_rolls_back_the_whole_stroke(client, sql, monkeypatch):
    """A failure after the stroke row is written must leave no stroke and no points (Req 5.4.4)."""
    from touchalytics_server import repository

    register(client, 12)
    real = repository.insert_points

    def fail_after_half(conn, stroke_id, points):
        real(conn, stroke_id, list(points)[:2])
        raise RuntimeError("simulated failure while inserting points")

    monkeypatch.setattr(repository, "insert_points", fail_after_half)
    r = client.post("/users/12/strokes", json=make_stroke())
    body = assert_error(r, "/users/{userId}/strokes", "post", 500, "INTERNAL_ERROR")
    assert "simulated" not in body["message"]  # no internals in the response
    assert count_rows(sql, "strokes") == 0 and count_rows(sql, "touch_points") == 0


def test_failure_mid_update_keeps_the_old_stroke(client, sql, monkeypatch):
    from touchalytics_server import repository

    register(client, 12)
    stroke = make_stroke()
    sid = client.post("/users/12/strokes", json=stroke).get_json()["strokeId"]

    def fail(conn, stroke_id, points):
        raise RuntimeError("simulated")

    monkeypatch.setattr(repository, "insert_points", fail)
    r = client.put(f"/strokes/{sid}", json={**stroke, "features": _features(startX=1.0)})
    assert_error(r, "/strokes/{strokeId}", "put", 500, "INTERNAL_ERROR")
    assert query(sql, "SELECT start_x FROM strokes") == [(EXAMPLE_FEATURES["startX"],)]
    assert count_rows(sql, "touch_points") == 4


# ---------------------------------------------------------------- TC-API-09: injection

INJECTIONS = ["12 OR 1=1", "12;DROP TABLE strokes", "1) OR (1=1", "1 UNION SELECT user_id FROM users"]


@pytest.mark.parametrize("raw", INJECTIONS + ["0", "-1", "012", "2147483648", "abc"])
def test_injection_in_path_is_rejected(client, sql, raw):
    register(client, 12)
    add_strokes(client, 12, 1)
    before = table_counts(sql)
    for method, url, path in [
        ("get", f"/users/{raw}/count", "/users/{userId}/count"),
        ("get", f"/users/{raw}/strokes", "/users/{userId}/strokes"),
        ("post", f"/users/{raw}/strokes", "/users/{userId}/strokes"),
    ]:
        r = getattr(client, method)(url, json=make_stroke())
        assert_error(r, path, method, 400, "VALIDATION_ERROR", "userId")
    if raw != "2147483648":  # beyond int32 is a bad user ID but a valid BIGINT stroke ID
        r = client.put(f"/strokes/{raw}", json=make_stroke())
        assert_error(r, "/strokes/{strokeId}", "put", 400, "VALIDATION_ERROR", "strokeId")
    assert table_counts(sql) == before


def test_injection_in_body_strings_is_stored_as_data(client, sql):
    register(client, 12)
    evil = "Pixel'); DROP TABLE strokes; --"
    assert client.post("/users/12/strokes", json=make_stroke(deviceModel=evil)).status_code == 201
    assert query(sql, "SELECT device_model FROM strokes") == [(evil,)]
    assert count_rows(sql, "use_cases") == 3


def test_injection_in_query_string_is_rejected(client):
    register(client, 12)
    r = client.get("/users/12/strokes?useCase=news'%20OR%20'1'='1")
    assert_error(r, "/users/{userId}/strokes", "get", 400, "VALIDATION_ERROR", "useCase")


# ---------------------------------------------------------------- authentication (until the trainer)

def test_authenticate_unknown_user_is_404(client):
    r = client.post("/authenticate/404", json={"features": EXAMPLE_FEATURES})
    assert_error(r, "/authenticate/{userId}", "post", 404, "NOT_FOUND")


def test_authenticate_before_enrollment_is_not_enrolled(client):
    register(client, 12)
    add_strokes(client, 12, 3)
    r = client.post("/authenticate/12", json={"features": EXAMPLE_FEATURES})
    body = assert_error(r, "/authenticate/{userId}", "post", 400, "NOT_ENROLLED")
    assert "3 of the 50" in body["message"]


def test_authenticate_without_a_model_is_503(client):
    register(client, 12)
    add_strokes(client, 12, ENROLL_MIN)
    r = client.post("/authenticate/12", json={"features": EXAMPLE_FEATURES})
    assert_error(r, "/authenticate/{userId}", "post", 503, "MODEL_UNAVAILABLE")


def test_authenticate_validates_the_body(client):
    register(client, 12)
    r = client.post("/authenticate/12", json={"features": _features(startX="x")})
    assert_error(r, "/authenticate/{userId}", "post", 400, "VALIDATION_ERROR", "features.startX")


# ---------------------------------------------------------------- generic errors

def test_unknown_route_and_wrong_method_use_the_error_shape(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.get_json()["error"] == "NOT_FOUND"
    r = client.delete("/users")
    assert r.status_code == 405 and set(r.get_json()) >= {"error", "message"}


def test_database_down_is_reported_by_health(database_url):
    from touchalytics_server import create_app

    broken = create_app({"DATABASE_URL": database_url.rsplit(":", 1)[0] + ":1/touchalytics_test"})
    r = broken.test_client().get("/health")
    assert r.status_code == 200 and r.get_json()["database"] == "unavailable"
    r = broken.test_client().post("/users", json={"userId": 1})
    assert r.status_code == 500 and r.get_json() == {"error": "INTERNAL_ERROR", "message": "internal server error"}
    broken.extensions["touchalytics.engine"].dispose()


def test_no_unregistered_id_is_created_by_reads(client, sql):
    client.get("/users/55/count")
    client.get("/users/55/strokes")
    assert count_rows(sql, "users") == 0


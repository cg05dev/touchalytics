"""Request validation without a database (SDD 7.1 layer 2, Req 6.4.2.1, 9.3.3).

Every bad input must fail with ValidationFailed naming the field, before any SQL could run.
"""
import json

import pytest

from conftest import make_stroke
from touchalytics_server.errors import ValidationFailed
from touchalytics_server.schemas import (
    USER_ID_MAX, AuthenticationRequest, StrokeInput, UserRegistration, parse_body, parse_bool,
    parse_positive_id, parse_use_case,
)


def body(obj) -> bytes:
    return json.dumps(obj).encode()


def field_of(model, raw: bytes) -> str:
    with pytest.raises(ValidationFailed) as exc:
        parse_body(model, raw)
    return exc.value.field


# ---------------------------------------------------------------- TC-API-01: user registration

def test_valid_user_registration():
    assert parse_body(UserRegistration, body({"userId": 12})).userId == 12


@pytest.mark.parametrize("raw", [
    body({"userId": 0}), body({"userId": -1}), body({"userId": "12"}), body({"userId": 1.5}),
    body({"userId": 2147483648}), body({"userId": True}), body({"userId": None}),
])
def test_invalid_user_ids_name_user_id(raw):
    assert field_of(UserRegistration, raw) == "userId"


@pytest.mark.parametrize("raw, field", [
    (body({}), "userId"),
    (body({"userId": 12, "extra": 1}), "extra"),
    (b"not json", "body"),
    (b"", "body"),
    (body([12]), "body"),
])
def test_malformed_registration_bodies(raw, field):
    assert field_of(UserRegistration, raw) == field


def test_integral_float_is_an_integer_as_json_schema_defines():
    assert parse_body(UserRegistration, b'{"userId": 12.0}').userId == 12


# ---------------------------------------------------------------- TC-API-03: stroke payloads

def test_valid_stroke_parses():
    s = parse_body(StrokeInput, body(make_stroke()))
    assert len(s.points) == 4 and s.features.phoneOrientation == 0


def _without(d: dict, key: str) -> dict:
    return {k: v for k, v in d.items() if k != key}


def _features(**changes) -> dict:
    f = make_stroke()["features"]
    f.update(changes)
    return f


@pytest.mark.parametrize("change, field", [
    ({"features": _without(make_stroke()["features"], "phoneOrientation")}, "features.phoneOrientation"),  # (a)
    ({"features": _features(startX="abc")}, "features.startX"),                                       # (b)
    ({"features": _features(startX="NaN")}, "features.startX"),                                       # (c)
    ({"features": _features(pressure2=0.5)}, "features.pressure2"),                                   # (d)
    ({"useCase": "Chess!"}, "useCase"),                                                                # (e) bad name
    ({"points": make_stroke()["points"][:3]}, "points"),                                               # (f)
    ({"endTime": 1_793_030_399_000}, "endTime"),                                                       # (g)
    ({"features": [0.0] * 30}, "features"),                                                            # (h)
    ({"clientStrokeId": "not-a-uuid"}, "clientStrokeId"),                                              # (i)
    ({"features": _features(startX=True)}, "features.startX"),
    ({"features": _features(phoneOrientation=0.5)}, "features.phoneOrientation"),
    ({"features": _features(phoneOrientation=4)}, "features.phoneOrientation"),
    ({"features": _features(trajectoryLength=-1.0)}, "features.trajectoryLength"),
    ({"features": _features(meanResultantLength=1.01)}, "features.meanResultantLength"),
    ({"features": _features(interStrokeTime=-5)}, "features.interStrokeTime"),
    ({"startTime": -1}, "startTime"),
    ({"startTime": 253_402_300_800_000, "endTime": 253_402_300_800_000}, "startTime"),
    ({"deviceModel": "x" * 65}, "deviceModel"),
    ({"deviceModel": None}, "deviceModel"),
    ({"useCase": 7}, "useCase"),
    ({"extra": 1}, "extra"),
])
def test_invalid_stroke_names_the_field(change, field):
    assert field_of(StrokeInput, body(make_stroke(**change))) == field


@pytest.mark.parametrize("index, key, value, field", [
    (2, "x", "12", "points.2.x"),
    (0, "t", -1, "points.0.t"),
    (1, "pressure", 1e39, "points.1.pressure"),  # does not fit the FLOAT column
    (3, "orientation", None, "points.3.orientation"),
])
def test_invalid_points_name_the_point(index, key, value, field):
    s = make_stroke()
    s["points"][index][key] = value
    assert field_of(StrokeInput, body(s)) == field


def test_missing_and_extra_point_fields():
    s = make_stroke()
    del s["points"][1]["size"]
    assert field_of(StrokeInput, body(s)) == "points.1.size"
    s = make_stroke()
    s["points"][0]["z"] = 1
    assert field_of(StrokeInput, body(s)) == "points.0.z"


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e400"])
def test_non_finite_json_numbers_are_rejected(literal):
    raw = body(make_stroke()).replace(b'"startX": 100.0', f'"startX": {literal}'.encode())
    assert field_of(StrokeInput, raw) == "features.startX"


def test_phone_orientation_sent_as_a_java_double_is_accepted():
    # The app's FeatureVector.toMap() holds Doubles, so Gson sends 0.0. JSON Schema calls 0.0 an integer.
    s = parse_body(StrokeInput, body(make_stroke(features=_features(phoneOrientation=3.0))))
    assert s.features.phoneOrientation == 3 and isinstance(s.features.phoneOrientation, int)


def test_too_many_points():
    s = make_stroke(points=make_stroke()["points"] * 2501)  # 10,004 points
    assert field_of(StrokeInput, body(s)) == "points"


def test_client_stroke_id_is_canonicalised():
    s = parse_body(StrokeInput, body(make_stroke(clientStrokeId="6F1C2D4E-1111-4222-8333-944455556666")))
    assert s.model_dump(mode="json")["clientStrokeId"] == "6f1c2d4e-1111-4222-8333-944455556666"


# ---------------------------------------------------------------- authentication body

def test_authentication_request():
    f = make_stroke()["features"]
    assert parse_body(AuthenticationRequest, body({"features": f, "sessionTag": "s1", "clientSequence": 3}))
    assert field_of(AuthenticationRequest, body({"features": _without(f, "phoneOrientation")})) \
        == "features.phoneOrientation"
    assert field_of(AuthenticationRequest, body({"features": f, "clientSequence": -1})) == "clientSequence"
    assert field_of(AuthenticationRequest, body({"features": f, "predictedUser": 3})) == "predictedUser"


# ---------------------------------------------------------------- TC-API-09: path and query values

@pytest.mark.parametrize("raw", ["12 OR 1=1", "12;DROP TABLE strokes", "1); DELETE FROM users; --",
                                 "1 UNION SELECT 1", "0", "-3", "012", "+12", "1.5", "abc", "",
                                 str(USER_ID_MAX + 1), "１２"])
def test_bad_path_ids_are_rejected(raw):
    with pytest.raises(ValidationFailed) as exc:
        parse_positive_id(raw, "userId", USER_ID_MAX)
    assert exc.value.field == "userId"


def test_good_path_id():
    assert parse_positive_id("2147483647", "userId", USER_ID_MAX) == USER_ID_MAX


@pytest.mark.parametrize("raw", ["news' OR '1'='1", "NEWS", "a", "x" * 33, "news;"])
def test_bad_use_case_query(raw):
    with pytest.raises(ValidationFailed):
        parse_use_case(raw)


def test_booleans():
    assert parse_bool(None, "f") is False and parse_bool("true", "f") is True
    with pytest.raises(ValidationFailed):
        parse_bool("1", "includePoints")

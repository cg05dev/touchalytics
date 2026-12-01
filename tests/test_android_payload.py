"""The Android client's request bodies are accepted by the contract and by the service (TC-INT-02).

StrokePayloadTest (JVM) builds the bodies from a captured stroke and checks them against
android/app/src/test/resources/stroke-input-golden.json. This test checks the same file against
api/openapi.yaml and against the service's own pydantic models, so a drift on either side fails.
"""
import json
import re
import sys

import pytest
from jsonschema import Draft202012Validator

from contract import FEATURE_ORDER, ROOT, load_openapi

sys.path.insert(0, str(ROOT / "server"))

from touchalytics_server import schemas  # noqa: E402
from touchalytics_server.errors import ValidationFailed  # noqa: E402

GOLDEN = ROOT / "android/app/src/test/resources/stroke-input-golden.json"
USE_CASES = ROOT / "android/app/src/main/java/com/project/touchalytics/usecase"
SPEC = load_openapi()


def golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def validate(component: str, body: dict) -> None:
    Draft202012Validator({"$ref": f"#/components/schemas/{component}", "components": SPEC["components"]},
                         format_checker=Draft202012Validator.FORMAT_CHECKER).validate(body)


def test_stroke_input_matches_the_openapi_schema():
    validate("StrokeInput", golden()["strokeInput"])


def test_authentication_request_matches_the_openapi_schema():
    validate("AuthenticationRequest", golden()["authenticationRequest"])


def test_the_service_accepts_the_stroke_input():
    body = golden()["strokeInput"]
    parsed = schemas.parse_body(schemas.StrokeInput, json.dumps(body).encode())
    assert str(parsed.clientStrokeId) == body["clientStrokeId"]
    assert len(parsed.points) == len(body["points"])


def test_session_stroke_input_matches_the_schema_and_is_accepted():
    """D13: a stroke with its session and swiper label."""
    body = golden()["sessionStrokeInput"]
    validate("StrokeInput", body)
    parsed = schemas.parse_body(schemas.StrokeInput, json.dumps(body).encode())
    assert (parsed.sessionTag, parsed.swiperLabel, parsed.captureMode) == (
        golden()["authenticationRequest"]["sessionTag"], "amy", "verification")


def test_lock_report_matches_the_schema_and_is_accepted():
    """D13: the lock report the app queues names the session its strokes were uploaded with."""
    body = golden()["lockReport"]
    validate("LockReport", body)
    schemas.parse_body(schemas.LockReport, json.dumps(body).encode())
    assert body["sessionTag"] == golden()["sessionStrokeInput"]["sessionTag"]


def test_the_service_accepts_the_authentication_request():
    schemas.parse_body(schemas.AuthenticationRequest, json.dumps(golden()["authenticationRequest"]).encode())


def test_features_are_in_contract_order_with_an_integer_orientation():
    features = golden()["strokeInput"]["features"]
    assert list(features) == FEATURE_ORDER
    assert type(features["phoneOrientation"]) is int


def test_point_times_start_at_zero_and_never_decrease():
    ts = [p["t"] for p in golden()["strokeInput"]["points"]]
    assert ts[0] == 0 and ts == sorted(ts)


def test_a_changed_body_is_rejected_so_the_check_has_teeth():
    body = golden()["strokeInput"]
    body["features"]["phoneOrientation"] = 4
    with pytest.raises(ValidationFailed):
        schemas.parse_body(schemas.StrokeInput, json.dumps(body).encode())


def test_every_registered_use_case_name_matches_the_contract():
    pattern = SPEC["components"]["schemas"]["UseCaseName"]["pattern"]
    names = []
    for source in sorted(USE_CASES.glob("*UseCase.java")):
        found = re.search(r'String name\(\) \{\s*return "([^"]+)";', source.read_text(encoding="utf-8"))
        if found:
            names.append(found.group(1))
    assert {"news", "image-comparison", "swipe-game"} <= set(names)
    for name in names:
        assert re.fullmatch(pattern, name), name

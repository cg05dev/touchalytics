"""HTTP routes (SDD 7.1, layer 1): parse and validate, call a service, shape the response.

Validation always happens before any database access, so an invalid request never reaches SQL
and never writes anything (Req 6.4.2.1). Routes match api/openapi.yaml; tests/server/
test_endpoints.py checks every response against the contract's schemas.
"""
from __future__ import annotations

import hmac

from flask import Blueprint, current_app, jsonify, request

from . import services
from .errors import Unauthorized
from .schemas import (
    STROKE_ID_MAX, USER_ID_MAX, AuthenticationRequest, LockReport, StrokeInput, UserRegistration, parse_body,
    parse_bool, parse_positive_id, parse_use_case,
)

api = Blueprint("api", __name__)


def _engine():
    return current_app.extensions["touchalytics.engine"]


def _store():
    return current_app.extensions["touchalytics.model_store"]


def _user_id(raw: str) -> int:
    return parse_positive_id(raw, "userId", USER_ID_MAX)


@api.get("/health")
def health():
    return jsonify(services.health(_engine()))


@api.post("/users")
def register_user():
    body = parse_body(UserRegistration, request.get_data())
    user, created = services.register_user(_engine(), body.userId)
    return jsonify(user), 201 if created else 200


@api.get("/users/<user_id>/count")
def stroke_count(user_id: str):
    uid = _user_id(user_id)
    return jsonify(services.stroke_count(_engine(), uid, current_app.config["ENROLL_MIN"]))


@api.post("/users/<user_id>/strokes")
def insert_stroke(user_id: str):
    uid = _user_id(user_id)
    body = parse_body(StrokeInput, request.get_data())
    result, created = services.insert_stroke(_engine(), uid, body.model_dump(mode="json"))
    return jsonify(result), 201 if created else 200


@api.post("/users/<user_id>/locks")
def report_lock(user_id: str):
    uid = _user_id(user_id)
    body = parse_body(LockReport, request.get_data())
    result, created = services.report_lock(_engine(), uid, body.model_dump(mode="json"))
    return jsonify(result), 201 if created else 200


@api.get("/users/<user_id>/strokes")
def list_strokes(user_id: str):
    uid = _user_id(user_id)
    use_case = parse_use_case(request.args.get("useCase"))
    include_legacy = parse_bool(request.args.get("includeLegacy"), "includeLegacy")
    include_points = parse_bool(request.args.get("includePoints"), "includePoints")
    return jsonify(services.list_strokes(_engine(), uid, use_case, include_legacy, include_points))


@api.put("/strokes/<stroke_id>")
def update_stroke(stroke_id: str):
    sid = parse_positive_id(stroke_id, "strokeId", STROKE_ID_MAX)
    body = parse_body(StrokeInput, request.get_data())
    return jsonify(services.update_stroke(_engine(), sid, body.model_dump(mode="json")))


@api.post("/authenticate/<user_id>")
def authenticate(user_id: str):
    uid = _user_id(user_id)
    body = parse_body(AuthenticationRequest, request.get_data())
    return jsonify(services.authenticate(_engine(), uid, body.model_dump(mode="json"),
                                         current_app.config["ENROLL_MIN"], _store()))


@api.post("/model/retrain")
def retrain():
    """D10: requires X-Admin-Token equal to ADMIN_TOKEN; with no token configured, always 401."""
    expected = current_app.config.get("ADMIN_TOKEN") or ""
    sent = request.headers.get("X-Admin-Token", "")
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        raise Unauthorized("missing or wrong X-Admin-Token")
    return jsonify(_store().retrain())

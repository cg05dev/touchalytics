"""The one error handler (SDD 7.1): every failure becomes the contract's `Error` body.

400 for validation, 404 for missing rows, 409 for conflicts, 503 when no model can be served,
500 for anything unexpected. Transactions are opened with `engine.begin()`, which rolls back on
any exception, so a 500 never leaves a partial stroke behind (Req 6.4.2.3).
"""
from __future__ import annotations

import logging
from typing import Optional

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    status = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.field = field

    def body(self) -> dict:
        out = {"error": self.code, "message": self.message}
        if self.field:
            out["field"] = self.field
        return out


class ValidationFailed(ApiError):
    status, code = 400, "VALIDATION_ERROR"


class NotEnrolled(ApiError):
    status, code = 400, "NOT_ENROLLED"


class NotFound(ApiError):
    status, code = 404, "NOT_FOUND"


class Conflict(ApiError):
    status, code = 409, "CONFLICT"


class ModelUnavailable(ApiError):
    status, code = 503, "MODEL_UNAVAILABLE"


class Unauthorized(ApiError):
    status, code = 401, "UNAUTHORIZED"


class RetrainInProgress(ApiError):
    status, code = 409, "RETRAIN_IN_PROGRESS"


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return jsonify(exc.body()), exc.status

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        # Unknown routes, wrong methods, oversized bodies: still the contract's Error shape.
        code = "NOT_FOUND" if exc.code == 404 else "VALIDATION_ERROR"
        return jsonify({"error": code, "message": exc.description or exc.name}), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):
        log.exception("unhandled error")  # the request body is not logged: it is biometric data
        return jsonify({"error": "INTERNAL_ERROR", "message": "internal server error"}), 500

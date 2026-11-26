"""Touchalytics Phase 2 web service (SDD Section 7).

Run locally (bound to localhost, debug off):

    export DATABASE_URL='mysql+pymysql://touchalytics_svc:PASSWORD@127.0.0.1:3306/touchalytics'
    server/.venv/bin/flask --app touchalytics_server run --host 127.0.0.1 --port 5001

The service is the only component that talks to MySQL (Req 5.4.7, 9.3.2). It does not import
firebase_admin (Req 7.4.1); Phase 1 data comes in through the migration script.
"""
from __future__ import annotations

import os
from typing import Any, Optional

from flask import Flask

from .db import make_engine
from .errors import register_error_handlers
from .routes import api

ENROLL_MIN = 50  # Req 10.3: defined once, here, and returned to the app as `required`.
MAX_BODY_BYTES = 4 * 1024 * 1024  # a 10,000-point stroke is about 1.2 MB of JSON


def create_app(config: Optional[dict[str, Any]] = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        ENROLL_MIN=int(os.environ.get("TOUCHALYTICS_ENROLL_MIN", ENROLL_MIN)),
        MAX_CONTENT_LENGTH=MAX_BODY_BYTES,
    )
    app.config.update(config or {})
    if not app.config["DATABASE_URL"]:
        raise RuntimeError("Set DATABASE_URL, e.g. mysql+pymysql://user:password@127.0.0.1:3306/touchalytics")

    app.json.sort_keys = False  # keep features in contract order in responses
    app.extensions["touchalytics.engine"] = make_engine(app.config["DATABASE_URL"])
    app.extensions["touchalytics.model_store"] = None  # set by the trainer's ModelStore (Section 8)
    register_error_handlers(app)
    app.register_blueprint(api)
    return app

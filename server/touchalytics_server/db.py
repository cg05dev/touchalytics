"""Database engine: pooled connections (Req 9.1), every session in UTC."""
from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine


def make_engine(url: str) -> Engine:
    """`url` is e.g. mysql+pymysql://touchalytics_svc:PASSWORD@127.0.0.1:3306/touchalytics."""
    engine = create_engine(
        url,
        pool_pre_ping=True,     # survive MySQL restarts and idle timeouts
        pool_recycle=3600,
        connect_args={"charset": "utf8mb4"},
    )

    @event.listens_for(engine, "connect")
    def _utc_session(dbapi_connection, _record):
        # DATETIME columns hold UTC, including CURRENT_TIMESTAMP defaults, whatever the server's zone.
        with dbapi_connection.cursor() as cur:
            cur.execute("SET time_zone = '+00:00'")

    return engine

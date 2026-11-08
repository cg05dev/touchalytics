"""Test fixtures. MySQL tests run against a throwaway MySQL 8.4 container.

Set MYSQL_TEST_URL=mysql://user:password@host:port to use an existing server instead
(the tests create and drop their own database). Without either, MySQL tests are skipped.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from urllib.parse import urlparse

import pytest

sys.path.insert(0, os.path.dirname(__file__))  # make `import contract` work

from contract import SCHEMA_PATH  # noqa: E402

MYSQL_IMAGE = "docker.io/library/mysql:8.4"
TEST_DATABASE = "touchalytics_test"


def _connect(params: dict, database: str | None = None, **kwargs):
    import pymysql

    return pymysql.connect(
        host=params["host"],
        port=params["port"],
        user=params["user"],
        password=params["password"],
        database=database,
        charset="utf8mb4",
        **kwargs,
    )


def _wait_until_ready(params: dict, timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            _connect(params, connect_timeout=2).close()
            return
        except Exception as exc:  # server still initializing
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"MySQL did not become ready in {timeout:.0f}s: {last_error}")


@pytest.fixture(scope="session")
def mysql_server():
    url = os.environ.get("MYSQL_TEST_URL")
    if url:
        u = urlparse(url)
        params = {"host": u.hostname, "port": u.port or 3306, "user": u.username, "password": u.password or ""}
        _wait_until_ready(params, timeout=10)
        yield params
        return

    runtime = shutil.which("podman") or shutil.which("docker")
    if not runtime:
        pytest.skip("MySQL tests need podman/docker or MYSQL_TEST_URL")

    name = f"touchalytics-test-{uuid.uuid4().hex[:8]}"
    password = "test-only-not-a-secret"
    subprocess.run(
        [runtime, "run", "-d", "--rm", "--name", name,
         "-e", f"MYSQL_ROOT_PASSWORD={password}",
         "-p", "127.0.0.1::3306", MYSQL_IMAGE],
        check=True, capture_output=True, text=True,
    )
    try:
        mapped = subprocess.run(
            [runtime, "port", name, "3306/tcp"], check=True, capture_output=True, text=True
        ).stdout.strip().splitlines()[0]
        params = {"host": "127.0.0.1", "port": int(mapped.rsplit(":", 1)[1]), "user": "root", "password": password}
        _wait_until_ready(params)
        yield params
    finally:
        subprocess.run([runtime, "rm", "-f", name], capture_output=True)


@pytest.fixture(scope="session")
def schema_db(mysql_server):
    """A fresh database with db/schema.sql loaded, dropped at the end of the session."""
    from pymysql.constants import CLIENT

    admin = _connect(mysql_server, client_flag=CLIENT.MULTI_STATEMENTS, autocommit=True)
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {TEST_DATABASE}")
        cur.execute(f"CREATE DATABASE {TEST_DATABASE}")
        cur.execute(f"USE {TEST_DATABASE}")
        cur.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        while cur.nextset():  # drain every statement's result so errors surface here
            pass
    try:
        yield mysql_server
    finally:
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {TEST_DATABASE}")
        admin.close()


@pytest.fixture
def db(schema_db):
    """A connection inside a transaction that is rolled back after each test."""
    conn = _connect(schema_db, database=TEST_DATABASE, autocommit=False)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()

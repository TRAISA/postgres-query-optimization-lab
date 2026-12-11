from __future__ import annotations

import os

import psycopg
import pytest

from query_lab.config import connect
from query_lab.generate import build
from tests.helpers import TEST_DB, TEST_SCALE, TEST_SEED


def _server_reachable() -> bool:
    try:
        with connect():
            return True
    except psycopg.OperationalError:
        return False


@pytest.fixture(scope="session")
def test_db() -> str:
    """A tiny copy of the warehouse (scale 0.01) in its own database, built once per run."""
    if not _server_reachable():
        if os.getenv("REQUIRE_DB") == "1":
            pytest.fail("PostgreSQL is not reachable; run `make setup` first")
        pytest.skip("PostgreSQL is not running (start it with `make setup`)")
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", [TEST_DB]).fetchone()
        if not exists:
            conn.execute(f"CREATE DATABASE {TEST_DB}")
    build(seed=TEST_SEED, scale=TEST_SCALE, database=TEST_DB, quiet=True)
    return TEST_DB


@pytest.fixture
def db(test_db: str):
    with connect(test_db) as conn:
        yield conn

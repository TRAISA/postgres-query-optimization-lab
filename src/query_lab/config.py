"""Project paths and database settings, read from environment variables or a .env file."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"
CASES_DIR = SQL_DIR / "cases"
RESULTS_DIR = PROJECT_ROOT / "results"
DOCS_DIR = PROJECT_ROOT / "docs"

load_dotenv(PROJECT_ROOT / ".env")


def conninfo(database: str | None = None) -> str:
    """libpq connection string. The defaults match docker-compose.yml."""
    return (
        f"host={os.getenv('POSTGRES_HOST', 'localhost')} "
        f"port={os.getenv('POSTGRES_PORT', '5405')} "
        f"dbname={database or os.getenv('POSTGRES_DB', 'maplecart_lab')} "
        f"user={os.getenv('POSTGRES_USER', 'bi')} "
        f"password={os.getenv('POSTGRES_PASSWORD', 'bi_local_only')}"
    )


def connect(database: str | None = None, autocommit: bool = True) -> psycopg.Connection:
    """Open a connection. Autocommit by default: benchmarks time single statements, and
    CREATE INDEX CONCURRENTLY or REFRESH ... CONCURRENTLY cannot run inside a transaction."""
    return psycopg.connect(conninfo(database), autocommit=autocommit)

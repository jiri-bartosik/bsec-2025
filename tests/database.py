"""Temporary PostGIS databases for the tests.

The server comes from the usual DB_* variables; the user must be allowed to create databases.
Without a reachable server the tests are skipped, except in CI (CI variable set), where they fail.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import psycopg2
import pytest
from psycopg2 import sql

from load import DB_PARAMS


@contextmanager
def maintenance_cursor() -> Iterator:
    conn = psycopg2.connect(**{**DB_PARAMS, "dbname": "postgres"}, connect_timeout=5)
    conn.autocommit = True  # CREATE DATABASE cannot run inside a transaction
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


@contextmanager
def temporary_database() -> Iterator[str]:
    """Create an empty database with PostGIS, yield its name and drop it afterwards."""
    name = f"bsec_test_{uuid4().hex[:12]}"
    try:
        with maintenance_cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    except psycopg2.OperationalError as error:
        if os.getenv("CI"):
            raise
        pytest.skip(f"no PostgreSQL server: {error}")
    try:
        with connection(name) as conn, conn.cursor() as cur:
            cur.execute("CREATE EXTENSION postgis")
            conn.commit()
        yield name
    finally:
        with maintenance_cursor() as cur:
            cur.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@contextmanager
def connection(database: str) -> Iterator:
    conn = psycopg2.connect(**{**DB_PARAMS, "dbname": database})
    try:
        yield conn
    finally:
        conn.close()

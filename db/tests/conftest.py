import pytest
from database import connection, temporary_database


@pytest.fixture(scope="session")
def database():
    with temporary_database() as name:
        yield name


@pytest.fixture
def conn(database):
    with connection(database) as conn:
        yield conn
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS hustota_dopravy, dopravni_nehody, weather, clusters")
        conn.commit()

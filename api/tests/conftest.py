from datetime import datetime

import pytest
from database import connection, temporary_database
from fastapi.testclient import TestClient
from load import compute_clusters, insert_accidents_data
from load_weather import insert_weather_data
from sample_data import accidents, weather
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ORIGIN = "http://localhost:5173"


@pytest.fixture(scope="session")
def database():
    """The sample accidents in three clusters, and two days of weather."""
    with temporary_database() as name:
        with connection(name) as conn:
            insert_accidents_data(conn, accidents())
            compute_clusters(conn, 3)
            insert_weather_data(conn, weather())
        yield name


@pytest.fixture(scope="session")
def app(database, tmp_path_factory):
    static = tmp_path_factory.mktemp("static")
    (static / "index.html").write_text("<title>map</title>", encoding="utf-8")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("DB_NAME", database)  # these are read when the app is imported
        env.setenv("CORS_ORIGINS", ORIGIN)
        env.setenv("STATIC_DIR", str(static))
        from main import app  # noqa: PLC0415

        yield app


@pytest.fixture
def client(app, monkeypatch):
    """No test uses the network or results cached by another test."""
    from app import crud, weather  # noqa: PLC0415
    from app.day_model import day_model_cache  # noqa: PLC0415

    def no_network(*args, **kwargs):
        raise OSError("no network in tests")

    monkeypatch.setattr(weather, "urlopen", no_network)
    for cache in (weather.forecast_cache, crud.heatmap_cache, crud.clusters_cache, day_model_cache):
        cache.clear()
    return TestClient(app, headers={"Origin": ORIGIN})


@pytest.fixture
def use_database(app):
    """Point the app to another database URL for one test."""
    from app.database import get_db  # noqa: PLC0415

    def use(url, **connect_args):
        engine = create_engine(url, connect_args=connect_args)

        def override():
            with Session(engine) as db:
                yield db

        app.dependency_overrides[get_db] = override

    yield use
    app.dependency_overrides.clear()


@pytest.fixture
def empty_database():
    with temporary_database() as name:
        yield name


@pytest.fixture
def today():
    from app.weather import BRNO_TIME  # noqa: PLC0415

    return datetime.now(BRNO_TIME).date()

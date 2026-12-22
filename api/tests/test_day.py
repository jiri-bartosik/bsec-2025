import io
import json
import threading
import time
from datetime import date, timedelta

import pytest
from database import connection

from app import weather
from app.cache import DataCache
from app.day_model import fit
from app.holidays import traffic_weekday

MONDAY = date(2024, 1, 1)


def mock_forecast(monkeypatch, day: str) -> list[str]:
    """Answer like Open-Meteo for one day; returns the list of requested URLs."""
    daily = {
        "time": [day],
        "temperature_2m_min": [1.5],
        "temperature_2m_max": [7.5],
        "precipitation_sum": [3.2],
    }
    requests = []

    def urlopen(url, timeout):
        requests.append(url)
        return io.BytesIO(json.dumps({"daily": daily}).encode())

    monkeypatch.setattr(weather, "urlopen", urlopen)
    return requests


def test_weekday_factors_include_days_without_accidents():
    # 14 accidents in four weeks = 0.5 a day. The first Monday is New Year's Day, so it counts as a Sunday:
    # Mondays 2, 2, 0 = 4/3 a day; Sundays 2, 0, 0, 0, 8 = 2 a day
    days = [MONDAY + timedelta(offset) for offset in (0, 7, 14, 27)]
    model = fit(dict(zip(days, (2, 2, 2, 8), strict=True)))
    assert model.weekday_factors == pytest.approx({0: 8 / 3, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 4})
    assert model.month_factors == pytest.approx({1: 1})


def test_month_factors_are_per_calendar_day():
    # 1 a day in January (31 days), 2 a day in February (29 days): mean 89 / 60
    accidents = {MONDAY + timedelta(offset): 1 if offset < 31 else 2 for offset in range(60)}
    assert fit(accidents).month_factors == pytest.approx({1: 60 / 89, 2: 120 / 89})


def test_day_uses_injury_accidents(client):
    # The data covers 2012-12-24 to 2023-10-13. Injury accidents: a Monday in May 2020, Fridays 2021-01-15
    # and 2023-10-13, and Monday 2019-07-01 (without a location)
    period = [date(2012, 12, 24) + timedelta(offset) for offset in range(3946)]
    assert period[-1] == date(2023, 10, 13)
    mean = 4 / len(period)
    fridays = sum(traffic_weekday(day) == 4 for day in period)
    januaries = sum(day.month == 1 for day in period)

    data = client.get("/day", params={"date": "2021-01-15"}).json()
    assert list(data) == ["date", "holiday", "factor", "weekday_factor", "month_factor", "weather"]
    assert data["weekday_factor"] == pytest.approx(2 / fridays / mean, abs=0.001)
    assert data["month_factor"] == pytest.approx(1 / januaries / mean, abs=0.001)
    assert data["factor"] == pytest.approx(data["weekday_factor"] * data["month_factor"], abs=0.005)
    # Accident 105 (24 December 2012) injured nobody
    assert client.get("/day", params={"date": "2021-12-24"}).json()["factor"] == 0


def test_recorded_weather(client):
    data = client.get("/day", params={"date": "2021-01-15"}).json()
    assert data["weather"] == {"source": "recorded", "temperature_min": -3.0, "temperature_max": 1.0, "rain": 12.0}
    assert client.get("/day", params={"date": "2021-01-16"}).json()["weather"]["source"] == "unknown"


def test_weather_table_is_optional(client, database):
    with connection(database) as conn, conn.cursor() as cur:
        cur.execute("ALTER TABLE weather RENAME TO hidden_weather")
        conn.commit()
        try:
            response = client.get("/day", params={"date": "2021-01-15"})
        finally:
            cur.execute("ALTER TABLE hidden_weather RENAME TO weather")
            conn.commit()
    assert response.json()["weather"]["source"] == "unknown"


def test_forecast_is_cached(client, today, monkeypatch):
    requests = mock_forecast(monkeypatch, today.isoformat())
    for _ in range(2):
        data = client.get("/day", params={"date": today.isoformat()}).json()
        assert data["weather"] == {"source": "forecast", "temperature_min": 1.5, "temperature_max": 7.5, "rain": 3.2}
    beyond = client.get("/day", params={"date": (today + timedelta(200)).isoformat()}).json()
    assert beyond["weather"]["source"] == "unknown"
    assert len(requests) == 1


def test_day_works_without_a_forecast(client, today):
    response = client.get("/day", params={"date": today.isoformat()})
    assert response.status_code == 200
    assert response.json()["weather"]["source"] == "unknown"


@pytest.mark.parametrize("answer", [b"<html>", b"{}", b'{"daily": {"time": ["2026-01-01"]}}', b"[]"])
def test_malformed_forecast_is_ignored(monkeypatch, answer):
    monkeypatch.setattr(weather, "urlopen", lambda *args, **kwargs: io.BytesIO(answer))
    assert weather.ForecastCache().get() == {}


def test_failed_forecast_is_retried_after_a_while(monkeypatch):
    monkeypatch.setattr(weather, "urlopen", lambda *args, **kwargs: io.BytesIO(b""))
    cache = weather.ForecastCache()
    assert cache.get() == {}
    mock_forecast(monkeypatch, "2026-01-01")
    assert cache.get() == {}
    monkeypatch.setattr(weather, "RETRY_SECONDS", 0)
    assert list(cache.get()) == ["2026-01-01"]


def test_hanging_forecast_does_not_block(monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(weather, "urlopen", lambda *args, **kwargs: release.wait(10))
    monkeypatch.setattr(weather, "TIMEOUT_SECONDS", 0.1)
    cache = weather.ForecastCache()
    started = time.monotonic()
    assert cache.get() == cache.get() == {}
    assert time.monotonic() - started < 1
    release.set()


def test_latest_day_is_a_year_ahead(client, today):
    assert client.get("/day", params={"date": (today + timedelta(365)).isoformat()}).status_code == 200
    assert client.get("/day", params={"date": (today + timedelta(366)).isoformat()}).status_code == 422


def test_data_cache_expires(monkeypatch):
    values = iter([None, 1, 2, 3])
    cache = DataCache(lambda db: next(values))
    assert [cache.get(None) for _ in range(3)] == [None, 1, 1]  # "nothing loaded yet" is not kept
    cache.clear()
    monkeypatch.setattr("app.cache.CACHE_SECONDS", 0)
    assert [cache.get(None) for _ in range(2)] == [2, 3]

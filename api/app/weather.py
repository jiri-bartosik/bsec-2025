"""Weather of a day in Brno, for information: the Open-Meteo forecast, or the recorded day from the database."""

import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, datetime
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import schemas

logger = logging.getLogger("uvicorn.error")

BRNO_TIME = ZoneInfo("Europe/Prague")
FORECAST_URL = "https://api.open-meteo.com/v1/forecast?" + urlencode(
    {
        "latitude": 49.195,
        "longitude": 16.608,
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_sum",
        "timezone": BRNO_TIME.key,
        "forecast_days": 16,  # the most Open-Meteo offers
    }
)
TIMEOUT_SECONDS = 4
CACHE_SECONDS, RETRY_SECONDS = 1800, 60


def download_forecast() -> dict[str, schemas.Weather]:
    """Weather by ISO date."""
    try:
        with urlopen(FORECAST_URL, timeout=TIMEOUT_SECONDS) as response:
            daily = json.load(response)["daily"]
        rows = zip(
            daily["time"],
            daily["temperature_2m_min"],
            daily["temperature_2m_max"],
            daily["precipitation_sum"],
            strict=True,
        )
        return {
            day: schemas.Weather(source="forecast", temperature_min=low, temperature_max=high, rain=rain)
            for day, low, high, rain in rows
        }
    except Exception as error:
        logger.warning("The weather forecast is not available: %s", error)
        raise


class ForecastCache:
    """Downloads in the background, so that a request never waits longer than TIMEOUT_SECONDS.

    The timeout of urlopen alone is not enough: it does not cover DNS and restarts with every read.
    """

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(1, thread_name_prefix="forecast")
        self._lock = threading.Lock()
        self.clear()

    def clear(self) -> None:
        self._download: Future | None = None
        self._started = 0.0

    def get(self) -> dict[str, schemas.Weather]:
        """Empty when the service is not available; it is then tried again after RETRY_SECONDS."""
        with self._lock:
            if self._download is None or self._is_stale(self._download):
                self._download = self._executor.submit(download_forecast)
                self._started = time.monotonic()
            download, deadline = self._download, self._started + TIMEOUT_SECONDS
        try:
            return download.result(timeout=max(0, deadline - time.monotonic()))
        except Exception:  # logged in download_forecast; the forecast is optional whatever went wrong
            return {}

    def _is_stale(self, download: Future) -> bool:
        if not download.done():
            return False
        return time.monotonic() - self._started >= (RETRY_SECONDS if download.exception() else CACHE_SECONDS)


forecast_cache = ForecastCache()


def get_weather(db: Session, day: date) -> schemas.Weather:
    unknown = schemas.Weather(source="unknown")
    if day >= datetime.now(BRNO_TIME).date():
        return forecast_cache.get().get(day.isoformat(), unknown)
    if db.scalar(text("SELECT to_regclass('weather')")) is None:  # loading the weather is optional
        return unknown
    query = text(
        """
        SELECT "teplota_minimální" AS temperature_min, "teplota_maximální" AS temperature_max, "úhrn_srážek" AS rain
        FROM weather
        WHERE datum = :day
        """
    )
    row = db.execute(query, {"day": day}).mappings().one_or_none()
    return schemas.Weather(source="recorded", **row) if row else unknown

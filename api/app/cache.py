import threading
import time
from collections.abc import Callable

from sqlalchemy.orm import Session

CACHE_SECONDS = 300  # the data changes only when db/load.py runs


class DataCache[T]:
    """Keeps one result computed from the database in this process.

    It is computed again after CACHE_SECONDS, so new data shows up without a restart. Concurrent
    requests wait for one computation instead of repeating it. Errors and None are not kept.
    """

    def __init__(self, compute: Callable[[Session], T]) -> None:
        self._compute = compute
        self._lock = threading.Lock()
        self.clear()

    def clear(self) -> None:
        self._value: T | None = None
        self._expires = 0.0

    def get(self, db: Session) -> T:
        with self._lock:
            if self._value is None or time.monotonic() >= self._expires:
                self._value = self._compute(db)
                self._expires = time.monotonic() + CACHE_SECONDS
            return self._value

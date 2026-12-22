"""How many injury accidents a day usually has compared with the average day in Brno.

factor = weekday x month; each is the number of accidents with an injury or death per calendar day,
days without one included, relative to the average (1). Public holidays count as Sundays.

It describes the whole city and does not change which places are risky. Rain is left out on purpose:
it did not improve the prediction for later years (docs/DECISIONS.md).
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cache import DataCache
from app.holidays import traffic_weekday


@dataclass(frozen=True)
class DayModel:
    first_day: date
    last_day: date
    weekday_factors: dict[int, float]  # 0 = Monday, see traffic_weekday
    month_factors: dict[int, float]

    @property
    def years(self) -> float:
        return ((self.last_day - self.first_day).days + 1) / 365.25


def fit(accidents: dict[date, int]) -> DayModel:
    """Fit on accidents by day. The first and last key bound the period; missing days had none."""
    first, last = min(accidents), max(accidents)
    days = [first + timedelta(offset) for offset in range((last - first).days + 1)]
    mean = sum(accidents.values()) / len(days)

    def factors(group: Callable[[date], int]) -> dict[int, float]:
        day_counts = Counter(map(group, days))
        accident_counts = Counter()
        for day, count in accidents.items():
            accident_counts[group(day)] += count
        return {key: accident_counts[key] / day_counts[key] / mean for key in day_counts}

    return DayModel(first, last, factors(traffic_weekday), factors(lambda day: day.month))


def load_day_model(db: Session) -> DayModel | None:
    """None when there are no injury accidents in the database."""
    query = text(
        """
        SELECT
            datum,
            COUNT(DISTINCT COALESCE(id_nehody, -objectid_1))
                FILTER (WHERE GREATEST(usmrceno_os, tezce_zran_os, lehce_zran_os) > 0)
        FROM dopravni_nehody
        WHERE datum IS NOT NULL
        GROUP BY datum
        """
    )
    accidents = {day: count for day, count in db.execute(query)}
    return fit(accidents) if any(accidents.values()) else None


day_model_cache = DataCache(load_day_model)

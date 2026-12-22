from datetime import date

import pytest

from app.holidays import easter_sunday, holiday_name, traffic_weekday


@pytest.mark.parametrize(
    "day", ["2010-04-04", "2016-03-27", "2019-04-21", "2023-04-09", "2024-03-31", "2027-03-28", "2049-04-18"]
)
def test_easter(day):
    expected = date.fromisoformat(day)
    assert easter_sunday(expected.year) == expected


def test_holidays_count_as_sundays():
    assert holiday_name(date(2026, 12, 24)) == "Štědrý den"
    assert traffic_weekday(date(2026, 12, 24)) == 6
    assert holiday_name(date(2027, 3, 29)) == "Velikonoční pondělí"
    assert holiday_name(date(2027, 3, 26)) == "Velký pátek"
    assert holiday_name(date(2015, 4, 3)) is None  # Good Friday became a holiday in 2016
    assert holiday_name(date(2026, 12, 23)) is None
    assert traffic_weekday(date(2026, 12, 23)) == 2

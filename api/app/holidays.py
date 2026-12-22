"""Czech public holidays. On a working day they have about as few injury accidents as a Sunday."""

from datetime import date, timedelta

SUNDAY = 6
GOOD_FRIDAY_SINCE = 2016
FIXED = {
    (1, 1): "Nový rok",
    (5, 1): "Svátek práce",
    (5, 8): "Den vítězství",
    (7, 5): "Den slovanských věrozvěstů Cyrila a Metoděje",
    (7, 6): "Den upálení mistra Jana Husa",
    (9, 28): "Den české státnosti",
    (10, 28): "Den vzniku Československa",
    (11, 17): "Den boje za svobodu a demokracii",
    (12, 24): "Štědrý den",
    (12, 25): "1. svátek vánoční",
    (12, 26): "2. svátek vánoční",
}


def easter_sunday(year: int) -> date:
    """Gauss's algorithm in the form valid for 1900-2099."""
    a, b, c = year % 19, year % 4, year % 7
    d = (19 * a + 24) % 30
    e = (2 * b + 4 * c + 6 * d + 5) % 7
    offset = d + e
    if (d, e) == (29, 6) or ((d, e) == (28, 6) and a > 10):  # noqa: PLR2004
        offset -= 7
    return date(year, 3, 22) + timedelta(offset)


def holiday_name(day: date) -> str | None:
    if name := FIXED.get((day.month, day.day)):
        return name
    after_easter = (day - easter_sunday(day.year)).days
    if after_easter == 1:
        return "Velikonoční pondělí"
    if after_easter == -2 and day.year >= GOOD_FRIDAY_SINCE:  # noqa: PLR2004
        return "Velký pátek"
    return None


def traffic_weekday(day: date) -> int:
    """0 = Monday; public holidays count as Sundays."""
    return SUNDAY if holiday_name(day) else day.weekday()

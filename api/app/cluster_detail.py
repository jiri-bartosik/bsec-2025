"""What the injury accidents of one cluster have in common: causes, types of collision and time."""

import re
from collections import Counter
from collections.abc import Iterable

from app import schemas

TOP = 3
MIN_FOR_SHARES = 5  # with fewer injury accidents the most common values would be chance
MIN_FOR_TIME = 20
WINDOW_HOURS = 3
SATURDAY = 5
PEDESTRIAN = "srážka s chodcem"

# Values that do not tell the driver what to look out for ("other ...", "not caused by the driver")
UNINFORMATIVE = re.compile(r"(jin[ýáé]|žádn|nezaviněn|neznám|nezjištěn)", re.IGNORECASE)

GIVING_WAY = "nedání přenosti v jízdě"  # misspelled in the dataset
# In that group the detailed cause only completes the sentence: "při odbočování vlevo" (when turning left)
GIVING_WAY_DETAIL = re.compile(r"(při|chodci|vozidlu|tramvaji|protijedoucímu)\b")
RENAMED = {
    'jízda na "červenou" 3-barevného semaforu': "jízda na červenou",
    "proti příkazu dopravní značky DEJ PŘEDNOST": "nerespektování značky Dej přednost",
    "proti příkazu dopravní značky STŮJ DEJ PŘEDNOST": "nerespektování značky Stůj, dej přednost",
    "srážka s jedoucím nekolejovým vozidlem": "srážka s jedoucím vozidlem",
    "srážka s vozidlem zaparkovaným, odstaveným": "srážka se zaparkovaným vozidlem",
}


def display_label(value: str) -> str:
    """Shorten official wording, drop the explanatory parentheses, start with a capital letter."""
    label = RENAMED.get(value) or " ".join(re.sub(r"\(.*\)", "", value).split())
    return label[:1].upper() + label[1:]


def cause_label(group: str | None, cause: str) -> str:
    """Display label of `pricina`; `group` is its broader category `hlavni_pricina`."""
    if group == GIVING_WAY and GIVING_WAY_DETAIL.match(cause):
        cause = f"nedání přednosti {cause}"
    return display_label(cause)


def top_shares(labels: Iterable[str | None]) -> list[schemas.Share]:
    """The most common labels; shares are of all known values, also those left out as uninformative."""
    counts = Counter(label for label in labels if label)
    total = counts.total()
    if total < MIN_FOR_SHARES:
        return []
    informative = [(label, count) for label, count in counts.items() if not UNINFORMATIVE.match(label)]
    informative.sort(key=lambda item: (-item[1], item[0]))
    return [schemas.Share(label=label, share=round(count / total, 3)) for label, count in informative[:TOP]]


def busiest_hours(hours: Iterable[int | None]) -> schemas.BusiestHours | None:
    """The three consecutive hours (possibly over midnight) with the most accidents."""
    counts = Counter(hour for hour in hours if hour in range(24))  # 25 = unknown
    total = counts.total()
    if total < MIN_FOR_TIME:
        return None
    windows = {start: sum(counts[(start + i) % 24] for i in range(WINDOW_HOURS)) for start in range(24)}
    start = max(windows, key=windows.get)
    end = (start + WINDOW_HOURS) % 24 or 24
    return schemas.BusiestHours(from_hour=start, to_hour=end, share=round(windows[start] / total, 3))


def weekend_share(weekdays: list[int]) -> float | None:
    if len(weekdays) < MIN_FOR_TIME:
        return None
    return round(sum(weekday >= SATURDAY for weekday in weekdays) / len(weekdays), 3)

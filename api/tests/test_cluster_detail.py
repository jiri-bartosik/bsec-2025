import pytest

from app.cluster_detail import busiest_hours, cause_label, display_label, top_shares, weekend_share

GIVING_WAY = "nedání přenosti v jízdě"


@pytest.mark.parametrize(
    ("group", "cause", "label"),
    [
        (GIVING_WAY, "chodci na vyznačeném přechodu", "Nedání přednosti chodci na vyznačeném přechodu"),
        (GIVING_WAY, "proti příkazu dopravní značky DEJ PŘEDNOST", "Nerespektování značky Dej přednost"),
        (GIVING_WAY, 'jízda na "červenou" 3-barevného semaforu', "Jízda na červenou"),
        ("nesprávé předjíždění", "při přejíždění byla přejeta čára", "Při přejíždění byla přejeta čára"),
        (None, "nepřizpůsobení rychlosti (náledí, (bláto) apod.)", "Nepřizpůsobení rychlosti"),
    ],
)
def test_cause_label(group, cause, label):
    assert cause_label(group, cause) == label


def test_display_label():
    assert display_label("srážka s jedoucím nekolejovým vozidlem") == "Srážka s jedoucím vozidlem"
    assert display_label("havárie") == "Havárie"


def test_uninformative_values_stay_in_the_denominator():
    labels = [*"AAABBCCD", "Jiný druh nehody", "Nezaviněná řidičem", None, None]
    assert [(item.label, item.share) for item in top_shares(labels)] == [("A", 0.3), ("B", 0.2), ("C", 0.2)]


def test_shares_need_five_accidents():
    assert top_shares("AAAA") == []
    assert [item.share for item in top_shares("AAAAA")] == [1.0]


def test_busiest_hours_need_twenty_known_hours():
    assert busiest_hours([8] * 19 + [25] * 50 + [None]) is None
    window = busiest_hours([15] * 6 + [16] * 5 + [17] * 5 + [3] * 4 + [25] * 50)
    assert (window.from_hour, window.to_hour, window.share) == (15, 18, 0.8)


def test_busiest_hours_around_midnight():
    window = busiest_hours([23] * 10 + [0] * 10 + [1] * 10)
    assert (window.from_hour, window.to_hour, window.share) == (23, 2, 1.0)
    window = busiest_hours([21] * 10 + [22] * 10 + [23] * 10)
    assert (window.from_hour, window.to_hour) == (21, 24)


def test_weekend_share():
    assert weekend_share([5] * 19) is None
    assert weekend_share([4] * 15 + [5, 5, 5, 6, 6]) == 0.25

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook
from shapely.geometry import LineString, Point

from dangerous_roads import calculate_severity, rank_roads
from preprocess_weather import load_sheet
from traffic import METRIC_CRS, vehicles_per_day

# Local metric origin inside Brno (S-JTSK)
X, Y = -598000, -1160000


def make_roads() -> gpd.GeoDataFrame:
    """Two parallel east-west roads 60 m apart: 1 km long and 50 m long."""
    return gpd.GeoDataFrame(
        {
            "id": [101, 102],
            "ObjectId": [1, 2],
            "car_2020": [10, 5],
            "truc_2020": [8, 4],
            "car_2021": [0, 5],
            "truc_2021": [0, 4],
        },
        geometry=[
            LineString([(X, Y), (X + 1000, Y)]),
            LineString([(X, Y + 60), (X + 50, Y + 60)]),
        ],
        crs=METRIC_CRS,
    )


def make_people(rows: list[dict]) -> gpd.GeoDataFrame:
    """Accident rows given as dicts; ``at`` is the position relative to the origin in metres."""
    defaults = {
        "datum": "2020-05-01",
        "usmrceno_os": 0,
        "tezce_zran_os": 0,
        "lehce_zran_os": 0,
        "hmotna_skoda_1": 0,
    }
    data = pd.DataFrame([defaults | row for row in rows])
    data["datum"] = pd.to_datetime(data["datum"])
    points = [Point(X + dx, Y + dy) for dx, dy in data.pop("at")]
    return gpd.GeoDataFrame(data, geometry=points, crs=METRIC_CRS)


def test_danger_index_matches_hand_computed_value():
    accidents = make_people(
        [
            {"id_nehody": 1, "at": (500, 10), "usmrceno_os": 1},
            {"id_nehody": 2, "at": (600, 10), "tezce_zran_os": 1, "lehce_zran_os": 2, "datum": "2021-05-01"},
        ]
        + [{"id_nehody": 10 + i, "at": (700, 5)} for i in range(10)]
    )
    accidents["severity"] = calculate_severity(accidents)
    road = rank_roads(accidents, make_roads()).set_index("road_id").loc[1]

    # 2021 was not counted, so 10 000 vehicles a day apply to both years of the period
    exposure = 2 * 10_000 * 365 * 1.0 / 1e6
    severity = 10 + (5 + 2) + 10 * 0.1
    # Segment length in the metric CRS is exact, so only output rounding differs
    assert road["million_vehicle_km"] == pytest.approx(exposure)
    assert road["accident_severity"] == pytest.approx(severity)
    assert road["danger_index"] == pytest.approx(severity / exposure, abs=1e-4)
    assert road["ranked"] and road["rank"] == 1


def test_accident_counts_only_for_the_nearest_segment():
    # Within 50 m of both roads, but nearer to road 2; the last one is too far from both
    accidents = make_people([{"id_nehody": 1, "at": (20, 40)}, {"id_nehody": 2, "at": (20, 111)}])
    accidents["severity"] = calculate_severity(accidents)
    result = rank_roads(accidents, make_roads()).set_index("road_id")
    assert result["accident_count"].to_dict() == {1: 0, 2: 1}


def test_short_and_sparse_segments_are_kept_but_not_ranked():
    # Road 2 has enough accidents but only 50 m; road 1 is long enough but has a single accident
    accidents = make_people([{"id_nehody": i, "at": (20, 61)} for i in range(12)] + [{"id_nehody": 99, "at": (500, 0)}])
    accidents["severity"] = calculate_severity(accidents)
    result = rank_roads(accidents, make_roads())
    assert len(result) == 2
    assert not result["ranked"].any() and result["rank"].isna().all()


def test_closest_counted_year_skips_both_zero_years():
    roads = pd.DataFrame(
        {
            "car_2010": [2, 0, 4, 0],
            "truc_2010": [10, 0, 20, 0],
            "car_2012": [3, 5, 0, 0],
            "truc_2012": [11, 9, 0, 0],
            "car_2020": [7, 6, 0, 0],
            "truc_2020": [12, 0, 0, 0],
        }
    )
    assert vehicles_per_day(roads, 2011).tolist()[:3] == [2000, 5000, 4000]  # first: tie, the earlier year wins
    assert vehicles_per_day(roads, 2020).tolist()[:3] == [7000, 6000, 4000]
    assert np.isnan(vehicles_per_day(roads, 2020)[3])  # never counted


def test_weather_sheet_keeps_months_shorter_than_31_days(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "teplota"
    for _ in range(3):
        sheet.append(["header"])
    sheet.append(["rok", "měsíc", *range(1, 32)])
    sheet.append([2020, 1, *[1.5] * 31])
    sheet.append([2020, 2, *[2.5] * 29])
    workbook.save(tmp_path / "weather.xlsx")

    series = load_sheet(pd.ExcelFile(tmp_path / "weather.xlsx"), "teplota", "temp_avg")
    assert len(series) == 31 + 29
    assert series[pd.Timestamp("2020-02-29")] == 2.5

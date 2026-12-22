import json
import sys

import pandas as pd
import psycopg2
import pytest
from openpyxl import Workbook
from sample_data import EXPECTED_TOTALS, NEAREST_ROAD_POINT, accident, accidents, collection, road, roads

import load
from load import compute_clusters, insert_accidents_data, insert_traffic_data, parse_date
from load_weather import insert_weather_data, read_xlsx


def fetch(conn, query: str, *params) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def cluster_ids(conn, table: str) -> list[int]:
    query = f"SELECT DISTINCT cluster_id FROM {table} WHERE cluster_id IS NOT NULL ORDER BY 1"
    return [cluster_id for (cluster_id,) in fetch(conn, query)]


def weather(temperature: float = 1.5) -> pd.DataFrame:
    days = pd.to_datetime(["2020-05-04", "2021-01-15"])
    return pd.DataFrame({"teplota_průměrná": [temperature, 2.5], "úhrn_srážek": [0.0, None]}, index=days)


def test_traffic_twice_does_not_duplicate_roads(conn, capsys):
    insert_traffic_data(conn, roads())
    insert_traffic_data(conn, roads())
    assert fetch(conn, "SELECT id, feature_id, car_2020 FROM hustota_dopravy ORDER BY id") == [
        (1, "1", 20),
        (2, "2", 5),
    ]
    assert "2 road segments (1 skipped" in capsys.readouterr().out


def test_accidents_twice_keeps_counts_and_applies_changes(conn, capsys):
    insert_accidents_data(conn, accidents())
    assert "8 records, 1 of them without a location" in capsys.readouterr().out

    changed = accidents()
    changed["features"][3]["properties"]["usmrceno_os"] = 2
    del changed["features"][7]
    insert_accidents_data(conn, changed)
    rows = fetch(conn, "SELECT objectid_1, usmrceno_os FROM dopravni_nehody ORDER BY 1")
    assert [object_id for object_id, _ in rows] == [1, 2, 3, 4, 5, 6, 7]
    assert rows[3] == (4, 2)


def test_weather_twice_keeps_counts_and_applies_changes(conn):
    insert_weather_data(conn, weather())
    insert_weather_data(conn, weather(temperature=9.5))
    assert fetch(conn, 'SELECT "teplota_průměrná", "úhrn_srážek" FROM weather ORDER BY datum') == [
        (9.5, 0.0),
        (2.5, None),
    ]


def test_weather_workbook(tmp_path):
    book = Workbook()
    book.active.title = "geografie stanice"
    sheet = book.create_sheet("teplota průměrná")
    for _ in range(4):
        sheet.append(["header"])
    sheet.append([2021, 2, *range(1, 29), None, None, 31])  # 31 February does not exist
    path = tmp_path / "weather.xlsx"
    book.save(path)

    data = read_xlsx(path)
    assert list(data.columns) == ["teplota_průměrná"]
    assert len(data) == 28
    assert data.loc["2021-02-28", "teplota_průměrná"] == 28


@pytest.mark.parametrize(
    ("insert", "good", "empty", "table"),
    [
        (insert_traffic_data, roads(), collection([road(1, None)]), "hustota_dopravy"),
        (insert_accidents_data, accidents(), {"error": "service unavailable"}, "dopravni_nehody"),
        (insert_weather_data, weather(), weather().iloc[:0], "weather"),
    ],
)
def test_empty_dataset_never_replaces_a_table(conn, insert, good, empty, table):
    insert(conn, good)
    before = fetch(conn, f"SELECT COUNT(*) FROM {table}")
    with pytest.raises(ValueError, match="left unchanged"):
        insert(conn, empty)
    assert fetch(conn, f"SELECT COUNT(*) FROM {table}") == before


def test_failed_load_keeps_the_old_table(conn):
    insert_accidents_data(conn, accidents())
    broken = accidents()
    broken["features"][0]["properties"]["lz"] = "not a number"
    with pytest.raises(psycopg2.Error):
        insert_accidents_data(conn, broken)
    conn.rollback()
    assert fetch(conn, "SELECT COUNT(*) FROM dopravni_nehody") == [(8,)]


def test_null_properties_and_ids_are_reported(conn, capsys):
    data = accidents()
    data["features"] += [
        {"type": "Feature", "geometry": None, "properties": None},
        accident(None, 200, (16.6, 49.2), "2020-01-01"),
        accident(1, 201, (16.6, 49.2), "2020-01-01"),
    ]
    data["features"][0]["properties"].update(OBJECTID_1=None, OBJECTID=1)
    insert_accidents_data(conn, data)
    assert "8 records" in (output := capsys.readouterr().out)
    assert "2 without id, 1 with a repeated id" in output


def test_clusters_count_accidents_not_people(conn):
    insert_accidents_data(conn, accidents())
    compute_clusters(conn, 3)
    totals = fetch(
        conn, "SELECT SUM(accidents), SUM(fatalities), SUM(serious_injuries), SUM(light_injuries) FROM clusters"
    )
    assert totals == [tuple(EXPECTED_TOTALS.values())]
    # All people of an accident share its cluster; an accident without a location has none
    assert fetch(conn, "SELECT COUNT(DISTINCT cluster_id) FROM dopravni_nehody WHERE id_nehody = 100") == [(1,)]
    assert fetch(conn, "SELECT cluster_id FROM dopravni_nehody WHERE objectid_1 = 6") == [(None,)]
    assert fetch(conn, "SELECT BOOL_AND(ST_Contains(hull, centroid)) FROM clusters") == [(True,)]


def test_clusters_are_reproducible(conn):
    query = "SELECT objectid_1, cluster_id FROM dopravni_nehody ORDER BY 1"
    insert_accidents_data(conn, accidents())
    compute_clusters(conn, 3)
    first = fetch(conn, query)
    insert_accidents_data(conn, collection(accidents()["features"][::-1]))
    compute_clusters(conn, 3)
    assert fetch(conn, query) == first


def test_smaller_k_leaves_no_old_clusters(conn):
    insert_accidents_data(conn, accidents())
    compute_clusters(conn, 5)
    assert cluster_ids(conn, "clusters") == cluster_ids(conn, "dopravni_nehody") == [0, 1, 2, 3, 4]
    compute_clusters(conn, 2)
    assert cluster_ids(conn, "clusters") == cluster_ids(conn, "dopravni_nehody") == [0, 1]


@pytest.mark.parametrize("k", [0, -1, 6])
def test_k_out_of_range_changes_nothing(conn, k):
    insert_accidents_data(conn, accidents())
    compute_clusters(conn, 2)
    with pytest.raises(ValueError, match="between 1 and"):
        compute_clusters(conn, k)
    assert cluster_ids(conn, "clusters") == [0, 1]


def test_clusters_drop_columns_of_the_old_schema(conn):
    insert_accidents_data(conn, accidents())
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE dopravni_nehody ADD centroid GEOMETRY(Point, 4326), ADD radius DOUBLE PRECISION")
    compute_clusters(conn, 2)
    query = "SELECT column_name FROM information_schema.columns WHERE table_name = 'dopravni_nehody'"
    assert not {"centroid", "radius"} & {name for (name,) in fetch(conn, query)}


def test_nearest_road_in_metres_uses_the_index(conn):
    insert_traffic_data(conn, roads())
    point = "ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 5514)"
    query = f"SELECT feature_id FROM hustota_dopravy ORDER BY ST_Transform(geometry, 5514) <-> {point} LIMIT 1"
    assert fetch(conn, query, *NEAREST_ROAD_POINT) == [("1",)]
    fetch(conn, "SELECT set_config('enable_seqscan', 'off', false)")
    plan = "\n".join(line for (line,) in fetch(conn, f"EXPLAIN {query}", *NEAREST_ROAD_POINT))
    assert "hustota_dopravy_geometry_5514_idx" in plan


@pytest.mark.parametrize("value", ["2010-07-08", "2010-07-08T00:00:00", "Thu, 08 Jul 2010 00:00:00 GMT"])
def test_parse_date(value):
    assert parse_date(value).date().isoformat() == "2010-07-08"


def test_command_line_reports_errors_without_a_traceback(conn, database, tmp_path, monkeypatch):
    monkeypatch.setitem(load.DB_PARAMS, "dbname", database)
    path = tmp_path / "accidents.geojson"
    path.write_text(json.dumps(accidents()), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["load.py", "accidents", str(path)])
    load.main()

    monkeypatch.setattr(sys, "argv", ["load.py", "clusters", "--k", "0"])
    with pytest.raises(SystemExit, match="error: --k must be between 1 and"):
        load.main()
    monkeypatch.setattr(sys, "argv", ["load.py", "traffic", str(tmp_path / "missing.geojson")])
    with pytest.raises(SystemExit, match="error: .*missing.geojson"):
        load.main()

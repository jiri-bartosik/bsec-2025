"""Small GeoJSON datasets in the format written by data/download.py, for the database and API tests."""

import pandas as pd

# Accidents without a null geometry, as the API should count them
EXPECTED_TOTALS = {"accidents": 5, "fatalities": 1, "serious_injuries": 1, "light_injuries": 3}

# From here road 1 (east) is about 87 m away and road 2 (north) 111 m, but in degrees road 2 is closer
NEAREST_ROAD_POINT = (16.6, 49.2)


def collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def accident(object_id, id_nehody, coordinates, datum, light=0, serious=0, deaths=0, **properties) -> dict:
    return {
        "type": "Feature",
        "id": object_id,
        "geometry": {"type": "Point", "coordinates": list(coordinates)} if coordinates else None,
        "properties": {
            "OBJECTID_1": object_id,
            "id_nehody": id_nehody,
            "datum": datum,
            "rok": int(datum[:4]),
            "lehce_zran_os": light,
            "tezce_zran_os": serious,
            "usmrceno_os": deaths,
            "GlobalID": f"accident-{object_id}",
            **properties,
        },
    }


def accidents() -> dict:
    """Six accidents on eight rows; every row of an accident repeats its injury counts."""
    return collection(
        [
            # Three people in one accident
            accident(1, 100, NEAREST_ROAD_POINT, "2020-05-04", light=2, serious=1, srazka="srážka s chodcem"),
            accident(2, 100, NEAREST_ROAD_POINT, "2020-05-04", light=2, serious=1, srazka="srážka s chodcem"),
            accident(3, 100, NEAREST_ROAD_POINT, "2020-05-04", light=2, serious=1, srazka="srážka s chodcem"),
            accident(4, 101, (16.6005, 49.2003), "2021-01-15", deaths=1),
            accident(5, 102, (16.65, 49.22), "2023-10-13", light=1),  # after the weather data ends
            accident(6, 103, None, "2019-07-01", light=4),
            accident(7, 104, (16.6501, 49.2201), "2018-03-02"),
            accident(8, 105, (16.55, 49.18), "2012-12-24"),
        ]
    )


def road(object_id: int, coordinates: list | None, cars: int = 10) -> dict:
    counts = {f"{kind}_{year}": value for year in range(2010, 2024) for kind, value in (("car", cars), ("truc", 8))}
    return {
        "type": "Feature",
        "id": object_id,
        "geometry": {"type": "LineString", "coordinates": coordinates} if coordinates else None,
        "properties": {
            "ObjectId": object_id,
            "datum_exportu": "2026-12-21",
            "GlobalID": f"road-{object_id}",
            **counts,
        },
    }


def roads() -> dict:
    return collection(
        [
            road(1, [[16.6012, 49.199], [16.6012, 49.201]], cars=20),
            road(2, [[16.599, 49.201], [16.601, 49.201]], cars=5),
            road(3, None),
        ]
    )


def weather() -> pd.DataFrame:
    """Daily weather as db/load_weather.py reads it from the workbook."""
    columns = {"teplota_minimální": [4.0, -3.0], "teplota_maximální": [15.0, 1.0], "úhrn_srážek": [0.0, 12.0]}
    return pd.DataFrame(columns, index=pd.to_datetime(["2020-05-04", "2021-01-15"]))

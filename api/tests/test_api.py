import pytest
from database import connection
from load import compute_clusters, insert_accidents_data
from sample_data import EXPECTED_TOTALS, accident, collection

CLUSTER_PROPERTIES = [
    "cluster_id",
    "accidents",
    "injury_accidents",
    "fatalities",
    "serious_injuries",
    "light_injuries",
    "rank_percent",
    "centroid_x",
    "centroid_y",
    "radius",
]


def clusters(client, **params) -> list[dict]:
    response = client.get("/clusters", params=params)
    assert response.status_code == 200
    return response.json()["features"]


def assert_unavailable(response):
    assert response.status_code == 503
    assert "detail" in response.json()
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "cache-control" not in response.headers


def test_clusters_contract(client):
    response = client.get("/clusters")
    assert response.json()["type"] == "FeatureCollection"
    assert response.headers["cache-control"] == "max-age=300"
    for feature in response.json()["features"]:
        assert list(feature) == ["type", "geometry", "properties"]
        assert feature["type"] == "Feature"
        assert feature["geometry"]["type"] == "Polygon"
        assert list(feature["properties"]) == CLUSTER_PROPERTIES


def test_cluster_totals_count_each_accident_once(client):
    features = clusters(client)
    assert {name: sum(f["properties"][name] for f in features) for name in EXPECTED_TOTALS} == EXPECTED_TOTALS


def test_cluster_zero_is_a_filter(client):
    assert [f["properties"]["cluster_id"] for f in clusters(client, cluster_id=0)] == [0]
    assert client.get("/clusters/0").json()["cluster_id"] == 0


def test_rank_is_by_injury_accidents(client):
    def ranks(**params):
        rows = [f["properties"] for f in clusters(client, **params)]
        return {(row["accidents"], row["injury_accidents"], row["rank_percent"]) for row in rows}

    assert ranks() == {(2, 2, 33.33), (2, 1, 66.67), (1, 0, None)}
    assert ranks(min_accidents=2) == {(2, 2, 33.33), (2, 1, 66.67)}  # still among all clusters


def test_cluster_detail(client):
    # Accident 100 (three people) and accident 101 (one death)
    cluster_id = next(f["properties"]["cluster_id"] for f in clusters(client) if f["properties"]["fatalities"])
    assert client.get(f"/clusters/{cluster_id}").json() == {
        "cluster_id": cluster_id,
        "accidents": 2,
        "injury_accidents": 2,
        "pedestrian_injury_accidents": 1,
        "fatalities": 1,
        "serious_injuries": 1,
        "light_injuries": 2,
        "rank_percent": 33.33,
        "first_year": 2012,
        "last_year": 2023,
        "injury_accidents_per_year": 0.2,
        "causes": [],
        "collisions": [],
        "busiest_hours": None,
        "weekend_share": None,
    }


def test_cluster_detail_shares_are_over_injury_accidents(client, use_database, empty_database):
    from app.database import DATABASE_URL  # noqa: PLC0415

    place, day = (16.6, 49.2), "2022-01-01"  # a Saturday
    left = {"hlavni_pricina": "nedání přenosti v jízdě", "pricina": "při odbočování vlevo", "hodina": 16}
    parked = {"pricina": "nesprávné otáčení nebo couvání", "srazka": "srážka s vozidlem zaparkovaným", "hodina": 9}
    injured = [accident(i, i, place, day, light=1, srazka="srážka s chodcem", **left) for i in range(1, 21)]
    # A second person of accident 1 with an unknown hour, and accidents without an injury
    others = [accident(21, 1, place, day, light=1, srazka="srážka s chodcem", **left | {"hodina": 25})]
    others += [accident(i, i, place, day, **parked) for i in range(22, 60)]
    with connection(empty_database) as conn:
        insert_accidents_data(conn, collection(injured + others))
        compute_clusters(conn, 1)
    use_database(DATABASE_URL.set(database=empty_database))

    detail = client.get("/clusters/0").json()
    assert (detail["accidents"], detail["injury_accidents"], detail["pedestrian_injury_accidents"]) == (58, 20, 20)
    assert detail["causes"] == [{"label": "Nedání přednosti při odbočování vlevo", "share": 1.0}]
    assert detail["collisions"] == [{"label": "Srážka s chodcem", "share": 1.0}]
    assert detail["busiest_hours"] == {"from": 14, "to": 17, "share": 1.0}
    assert detail["weekend_share"] == 1.0


def test_unknown_cluster_is_404(client):
    assert client.get("/clusters/3").status_code == 404


def test_heatmap_has_only_injury_accidents(client):
    response = client.get("/heatmap")
    assert response.headers["cache-control"] == "max-age=300"
    assert response.json()["type"] == "FeatureCollection"
    # Accidents 100 (three rows, counted once), 101 and 102; 103 has no location, 104 and 105 no injury
    features = response.json()["features"]
    assert [f["properties"] for f in features] == [{"injury_accidents": 1}] * 3
    assert features[0] == {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [16.6, 49.2]},
        "properties": {"injury_accidents": 1},
    }


def test_min_accidents(client):
    counts = [f["properties"]["accidents"] for f in clusters(client)]
    assert sorted(counts) == [1, 2, 2]
    assert [f["properties"]["accidents"] for f in clusters(client, min_accidents=2)] == [2, 2]
    assert clusters(client, min_accidents=3) == []


@pytest.mark.parametrize(
    "url",
    [
        "/clusters?min_accidents=0",
        "/clusters?min_accidents=99999999999",
        "/clusters?cluster_id=99999999999",
        "/clusters?cluster_id=-1",
        "/clusters/99999999999",
        "/clusters/-1",
        "/day",
        "/day?date=tomorrow",
        "/day?date=2009-12-31",
        "/day?date=2999-01-01",
    ],
)
def test_out_of_range_parameters_are_rejected(client, url):
    assert client.get(url).status_code == 422


def test_cors_allows_only_the_configured_origin(client):
    assert client.get("/clusters").headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.get("/clusters", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in other.headers


def test_large_responses_are_compressed(client):
    assert client.get("/clusters", headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in client.get("/clusters", headers={"Accept-Encoding": "identity"}).headers


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_missing_tables_return_503(client, use_database, empty_database):
    from app.database import DATABASE_URL  # noqa: PLC0415

    use_database(DATABASE_URL.set(database=empty_database))
    for path in ("/clusters", "/clusters/0", "/heatmap", "/day?date=2020-05-04"):
        assert_unavailable(client.get(path))
    assert client.get("/health").status_code == 200  # the database itself answers


def test_unreachable_database_returns_503(client, use_database):
    use_database("postgresql+psycopg2://nobody@127.0.0.1:1/none", connect_timeout=2)
    assert_unavailable(client.get("/clusters"))
    assert_unavailable(client.get("/health"))


def test_frontend_is_served_without_hiding_the_api(client):
    response = client.get("/")
    assert response.headers["content-type"].startswith("text/html")
    assert "map" in response.text
    assert client.get("/missing").status_code == 404

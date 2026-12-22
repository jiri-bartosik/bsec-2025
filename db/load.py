"""Load the source datasets into PostGIS and compute the risk locations (accident clusters).

Usage (run from the repository root or from db/):
    python db/load.py traffic   data/intenzita.geojson
    python db/load.py accidents data/nehody.geojson
    python db/load.py weather   analysis/weather_data.xlsx
    python db/load.py clusters  [--k 1000]      (again after every 'accidents')

Every command replaces the whole table in one transaction, so it can be re-run at any time.

Connection settings come from DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD
(a .env file in the repository root is read automatically).
"""

import argparse
import json
import sys
from datetime import datetime
from os import getenv
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values
from shapely.geometry import shape
from shapely.ops import linemerge

from load_weather import insert_weather_data, read_xlsx

load_dotenv()

DB_PARAMS = {
    "dbname": getenv("DB_NAME", "bsec"),
    "user": getenv("DB_USER", "bsec"),
    "password": getenv("DB_PASSWORD"),
    "host": getenv("DB_HOST", "localhost"),
    "port": getenv("DB_PORT", "5432"),
}

TRAFFIC_YEARS = range(2010, 2024)
TRAFFIC_COLUMNS = [f"{kind}_{year}" for year in TRAFFIC_YEARS for kind in ("car", "truc")]

ACCIDENT_TEXT_COLUMNS = [
    "zuj", "alkohol_vinik", "hlavni_pricina", "srazka", "nasledky", "pricina", "stav_vozovky",
    "povetrnostni_podm", "rozhled", "misto_nehody", "druh_komun", "pneumatiky", "druh_pohonu", "druh_vozidla",
    "mestska_cast", "pohlavi", "alkohol", "den_v_tydnu", "mesic_t", "katastr", "nasledek", "ozn_osoba",
    "zavineni", "viditelnost", "situovani", "osoba", "stav_ridic", "doba",
]  # fmt: skip
ACCIDENT_NUMBER_COLUMNS = [
    "lz", "den", "vek", "rok_nar", "rok", "tz", "smrt", "lehce_zran_os", "tezce_zran_os", "usmrceno_os",
    "id_vozidla", "hodina", "ovlivneni_ridice", "cas", "mesic", "e", "d", "id_nehody", "skoda_vozidlo",
]  # fmt: skip

HULL_PADDING_METRES = 20


def create_traffic_table(conn) -> None:
    """Drop and recreate the table; the caller commits together with the new rows."""
    traffic_columns = ",\n".join(f"{column} INTEGER" for column in TRAFFIC_COLUMNS)
    with conn.cursor() as cur:
        cur.execute(
            f"""
            DROP TABLE IF EXISTS hustota_dopravy;
            CREATE TABLE hustota_dopravy (
                id SERIAL PRIMARY KEY,
                feature_id TEXT NOT NULL,
                geometry GEOMETRY(LineString, 4326),
                {traffic_columns},
                datum_exportu TIMESTAMP,
                objectid INTEGER,
                globalid TEXT
            );
            CREATE INDEX hustota_dopravy_geometry_idx ON hustota_dopravy USING GIST (geometry);
            -- For nearest-road searches in metres
            CREATE INDEX hustota_dopravy_geometry_5514_idx
                ON hustota_dopravy USING GIST (ST_Transform(geometry, 5514));
            """
        )


def create_accidents_table(conn) -> None:
    """Drop and recreate the table; the caller commits together with the new rows."""
    columns = ",\n".join(
        [f"{column} TEXT" for column in ACCIDENT_TEXT_COLUMNS]
        + [f"{column} BIGINT" for column in ACCIDENT_NUMBER_COLUMNS]
    )
    with conn.cursor() as cur:
        cur.execute(
            f"""
            DROP TABLE IF EXISTS dopravni_nehody;
            CREATE TABLE dopravni_nehody (
                objectid_1 BIGINT PRIMARY KEY,
                geometry GEOMETRY(Point, 4326),
                {columns},
                datum DATE,
                hmotna_skoda_1 BIGINT,
                globalid TEXT,
                cluster_id INTEGER  -- filled in by compute_clusters
            );
            CREATE INDEX dopravni_nehody_geometry_idx ON dopravni_nehody USING GIST (geometry);
            CREATE INDEX dopravni_nehody_cluster_idx ON dopravni_nehody (cluster_id);
            """
        )


def load_geojson(file_path: Path) -> dict:
    with open(file_path, encoding="utf-8") as file:
        return json.load(file)


def parse_date(value):
    """data/download.py writes ISO dates; the other formats occur in manual exports from data.brno.cz."""
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%a, %d %b %Y %H:%M:%S GMT", "%m/%d/%Y %I:%M:%S %p"):
        try:
            return datetime.strptime(str(value), fmt)
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {value!r}")


def first_value(properties: dict, *names: str):
    """The first of the named properties that is not null."""
    return next((properties[name] for name in names if properties.get(name) is not None), None)


def insert_rows(cur, table: str, columns: list[str], rows: list[tuple]) -> int:
    """Insert the rows, skipping repeated primary keys, and return how many the table now has."""
    execute_values(
        cur, f"INSERT INTO {table} ({', '.join(columns)}) VALUES %s ON CONFLICT DO NOTHING", rows, page_size=1000
    )
    cur.execute(f"ANALYZE {table}")
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    return cur.fetchone()[0]


def insert_traffic_data(conn, data: dict) -> None:
    """Replace the hustota_dopravy table with the road segments of a GeoJSON FeatureCollection."""
    rows = []
    skipped = 0
    for feature in data.get("features") or []:
        properties = {key.lower(): value for key, value in (feature.get("properties") or {}).items()}
        feature_id = feature.get("id") if feature.get("id") is not None else properties.get("objectid")
        geometry = shape(feature["geometry"]) if feature.get("geometry") else None
        if geometry is not None and geometry.geom_type == "MultiLineString":
            geometry = linemerge(geometry)
        if feature_id is None or geometry is None or geometry.is_empty or geometry.geom_type != "LineString":
            skipped += 1
            continue
        rows.append(
            (
                str(feature_id),
                f"SRID=4326;{geometry.wkt}",
                *(properties.get(column) for column in TRAFFIC_COLUMNS),
                parse_date(properties.get("datum_exportu")),
                properties.get("objectid"),
                properties.get("globalid"),
            )
        )
    if not rows:
        raise ValueError("The file has no usable road segments; the hustota_dopravy table was left unchanged.")

    columns = ["feature_id", "geometry", *TRAFFIC_COLUMNS, "datum_exportu", "objectid", "globalid"]
    with conn.cursor() as cur:
        create_traffic_table(conn)
        count = insert_rows(cur, "hustota_dopravy", columns, rows)
    conn.commit()
    print(f"hustota_dopravy now has {count} road segments ({skipped} skipped: no id or no single line geometry).")


def insert_accidents_data(conn, data: dict) -> None:
    """Replace the dopravni_nehody table with the records of a GeoJSON FeatureCollection."""
    rows = []
    without_id = without_location = 0
    for feature in data.get("features") or []:
        properties = feature.get("properties") or {}
        object_id = first_value(properties, "OBJECTID_1", "OBJECTID")
        if object_id is None:
            without_id += 1
            continue
        coordinates = (feature.get("geometry") or {}).get("coordinates")
        if coordinates:
            lon, lat = coordinates[:2]
            geometry = f"SRID=4326;POINT({lon} {lat})"
        else:
            without_location += 1
            geometry = None
        datum = parse_date(properties.get("datum"))
        rows.append(
            (
                object_id,
                geometry,
                *(properties.get(column) for column in ACCIDENT_TEXT_COLUMNS),
                *(properties.get(column) for column in ACCIDENT_NUMBER_COLUMNS),
                datum.date() if datum else None,
                first_value(properties, "hmotna_skoda_1", "hmotna_skoda"),
                properties.get("GlobalID"),
            )
        )
    if not rows:
        raise ValueError("The file has no usable accident records; the dopravni_nehody table was left unchanged.")

    columns = [
        "objectid_1", "geometry", *ACCIDENT_TEXT_COLUMNS, *ACCIDENT_NUMBER_COLUMNS, "datum", "hmotna_skoda_1",
        "globalid",
    ]  # fmt: skip
    with conn.cursor() as cur:
        create_accidents_table(conn)
        count = insert_rows(cur, "dopravni_nehody", columns, rows)
    conn.commit()
    print(
        f"dopravni_nehody now has {count} records, {without_location} of them without a location "
        f"(skipped: {without_id} without id, {len(rows) - count} with a repeated id)."
    )
    print("The records have no clusters yet: run 'python db/load.py clusters' next.")


def compute_clusters(conn, k: int) -> None:
    """Group accident locations into k clusters (k-means) and store them in the clusters table.

    Each accident counts once, however many people (rows) it involved. Clustering runs in S-JTSK
    (EPSG:5514) so that distances are in metres; the radius is the distance in metres from the
    centroid to the furthest accident, the hull is padded so that single points stay visible.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(DISTINCT geometry) FROM dopravni_nehody")
        (locations,) = cur.fetchone()
        if not 1 <= k <= locations:
            raise ValueError(f"--k must be between 1 and the number of accident locations ({locations}), got {k}.")

        cur.execute("ALTER TABLE dopravni_nehody ADD COLUMN IF NOT EXISTS cluster_id INTEGER")
        conn.commit()  # release the lock before the slow part

        cur.execute(
            """
            CREATE TEMP TABLE clustered ON COMMIT DROP AS
            SELECT *, ST_ClusterKMeans(ST_Transform(geometry, 5514), %(k)s) OVER (ORDER BY accident) AS cluster_id
            FROM (
                SELECT DISTINCT ON (accident)
                    COALESCE(id_nehody, -objectid_1) AS accident, geometry, usmrceno_os, tezce_zran_os, lehce_zran_os
                FROM dopravni_nehody
                WHERE geometry IS NOT NULL
                ORDER BY accident, objectid_1
            ) accidents;

            CREATE TEMP TABLE new_clusters ON COMMIT DROP AS
            SELECT
                cluster_id,
                centroid,
                MAX(ST_Distance(geometry::geography, centroid::geography)) AS radius,
                ST_Buffer(ST_ConvexHull(ST_Collect(geometry))::geography, %(padding)s)::geometry AS hull,
                COUNT(*) AS accidents,
                COALESCE(SUM(usmrceno_os), 0) AS fatalities,
                COALESCE(SUM(tezce_zran_os), 0) AS serious_injuries,
                COALESCE(SUM(lehce_zran_os), 0) AS light_injuries
            FROM clustered
            JOIN (
                SELECT cluster_id, ST_Centroid(ST_Collect(geometry)) AS centroid FROM clustered GROUP BY cluster_id
            ) centroids USING (cluster_id)
            GROUP BY cluster_id, centroid;

            CREATE TABLE IF NOT EXISTS clusters (
                cluster_id INTEGER PRIMARY KEY,
                centroid GEOMETRY(Point, 4326) NOT NULL,
                radius DOUBLE PRECISION NOT NULL,
                hull GEOMETRY(Polygon, 4326) NOT NULL,
                accidents INTEGER NOT NULL,
                fatalities INTEGER NOT NULL,
                serious_injuries INTEGER NOT NULL,
                light_injuries INTEGER NOT NULL
            );
            """,
            {"k": k, "padding": HULL_PADDING_METRES},
        )

        # Readers see the old clusters until the commit
        cur.execute(
            """
            UPDATE dopravni_nehody d
            SET cluster_id = c.cluster_id
            FROM clustered c
            WHERE COALESCE(d.id_nehody, -d.objectid_1) = c.accident
              AND d.geometry IS NOT NULL
              AND d.cluster_id IS DISTINCT FROM c.cluster_id;

            DELETE FROM clusters;
            INSERT INTO clusters SELECT * FROM new_clusters ORDER BY cluster_id;

            CREATE INDEX IF NOT EXISTS dopravni_nehody_cluster_idx ON dopravni_nehody (cluster_id);
            -- Older versions repeated these on every record
            ALTER TABLE dopravni_nehody DROP COLUMN IF EXISTS centroid, DROP COLUMN IF EXISTS radius;
            """
        )
        cur.execute("SELECT COUNT(*), SUM(accidents) FROM clusters")
        clusters, accidents = cur.fetchone()
        conn.commit()

        conn.autocommit = True  # VACUUM cannot run inside a transaction
        cur.execute("VACUUM ANALYZE dopravni_nehody")
        cur.execute("VACUUM ANALYZE clusters")
        conn.autocommit = False
    print(f"clusters now has {clusters} clusters of {accidents} accidents.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("traffic", help="load road traffic intensity GeoJSON").add_argument("path", type=Path)
    commands.add_parser("accidents", help="load traffic accidents GeoJSON").add_argument("path", type=Path)
    commands.add_parser("weather", help="load the CHMI daily weather workbook").add_argument("path", type=Path)
    clusters = commands.add_parser("clusters", help="cluster accident locations (run after 'accidents')")
    clusters.add_argument("--k", type=int, default=1000, help="number of clusters (default: 1000)")
    args = parser.parse_args()

    try:
        run(args)
    except (OSError, ValueError, psycopg2.Error) as error:
        sys.exit(f"error: {str(error).strip()}")


def run(args: argparse.Namespace) -> None:
    conn = psycopg2.connect(**DB_PARAMS)
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        conn.commit()

        if args.command == "traffic":
            insert_traffic_data(conn, load_geojson(args.path))
        elif args.command == "accidents":
            insert_accidents_data(conn, load_geojson(args.path))
        elif args.command == "weather":
            insert_weather_data(conn, read_xlsx(args.path))
        elif args.command == "clusters":
            compute_clusters(conn, args.k)
    finally:
        conn.close()


if __name__ == "__main__":
    main()

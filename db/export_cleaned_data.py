"""Export the accident records joined with traffic on the nearest road to a CSV.

Produces the dataset used by analysis/accident_statistics.ipynb, the background analysis for
detecting risk locations: one row per person involved,
with the attributes the notebook needs, the nearest road segment, its distance in metres and its
traffic in the counted year closest to the accident. Traffic is empty when the road is over 100 m
away. Daily weather is not included; the notebook reads it from analysis/weather_data.csv.

Usage:
    python db/export_cleaned_data.py [output.csv.gz]
"""

import argparse
import gzip
from pathlib import Path

import psycopg2

from load import DB_PARAMS, TRAFFIC_YEARS

DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "analysis" / "cleaned_data.csv.gz"
MAX_TRAFFIC_DISTANCE_M = 100

# car_YYYY = thousands of motor vehicles per day, truc_YYYY = percentage of trucks and buses.
# Both are 0 in a year when the road was not counted.
COUNTS = ", ".join(f"({year}, road.car_{year}, road.truc_{year})" for year in TRAFFIC_YEARS)

QUERY = f"""
SELECT
    dn.id_nehody,
    dn.datum,
    dn.hodina,
    ST_X(dn.geometry) AS lon,
    ST_Y(dn.geometry) AS lat,
    dn.osoba,
    dn.pohlavi,
    dn.vek,
    dn.usmrceno_os,
    dn.tezce_zran_os,
    dn.lehce_zran_os,
    road.objectid AS road_id,
    round(road.distance::numeric, 2) AS distance_to_road,
    traffic.cars * 1000 AS vehicles_per_day,
    traffic.trucks AS truck_percent
FROM dopravni_nehody dn
CROSS JOIN LATERAL (
    -- Metres (S-JTSK): degrees would favour roads to the east or west
    SELECT h.*, ST_Distance(ST_Transform(h.geometry, 5514), ST_Transform(dn.geometry, 5514)) AS distance
    FROM hustota_dopravy h
    ORDER BY ST_Transform(h.geometry, 5514) <-> ST_Transform(dn.geometry, 5514), h.objectid
    LIMIT 1
) road
LEFT JOIN LATERAL (
    SELECT cars, trucks
    FROM (VALUES {COUNTS}) AS counts (year, cars, trucks)
    WHERE (cars > 0 OR trucks > 0) AND road.distance <= {MAX_TRAFFIC_DISTANCE_M}
    ORDER BY abs(year - extract(year FROM dn.datum)), year
    LIMIT 1
) traffic ON true
ORDER BY dn.objectid_1
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, nargs="?", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    # mtime=0 keeps the archive identical between runs on the same data
    with (
        psycopg2.connect(**DB_PARAMS) as conn,
        conn.cursor() as cur,
        gzip.GzipFile(args.output, "wb", mtime=0) as file,
    ):
        cur.copy_expert(f"COPY ({QUERY}) TO STDOUT WITH (FORMAT csv, HEADER)", file)
        print(f"Exported {cur.rowcount} rows to {args.output}")


if __name__ == "__main__":
    main()

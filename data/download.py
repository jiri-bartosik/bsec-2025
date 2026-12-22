"""Download the two source datasets from data.brno.cz as GeoJSON (WGS 84).

Writes nehody.geojson (accidents) and intenzita.geojson (traffic intensity) next to this
script; both are ignored by git. Only the standard library is needed.

Usage:
    python data/download.py [accidents] [traffic]     # both by default
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
SERVICES = "https://services6.arcgis.com/fUWVlHWZNxUvTUh8/arcgis/rest/services"
DATASETS = {
    "accidents": (f"{SERVICES}/dopravni_nehody/FeatureServer/0", "nehody.geojson"),
    "traffic": (f"{SERVICES}/intenzita_dopravy_pentlogramy/FeatureServer/0", "intenzita.geojson"),
}
PAGE_SIZE = 2000  # the server's limit
WORKERS = 4  # stay polite to the public server


def fetch(url: str, **params) -> dict:
    with urlopen(f"{url}?{urlencode(params)}", timeout=60) as response:
        data = json.load(response)
    if "error" in data:  # ArcGIS reports errors with HTTP status 200
        raise RuntimeError(f"{url}: {data['error']}")
    return data


def iso_date(value):
    """Epoch milliseconds (how ArcGIS returns dates) to YYYY-MM-DD; other values are kept."""
    if isinstance(value, int | float):
        return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)).date().isoformat()
    return value


def download(url: str, output: Path) -> None:
    layer = fetch(url, f="json")
    id_field = layer["objectIdField"]
    date_fields = [field["name"] for field in layer["fields"] if field["type"].startswith("esriFieldTypeDate")]
    count = fetch(f"{url}/query", where="1=1", returnCountOnly="true", f="json")["count"]

    def fetch_page(offset: int) -> list[dict]:
        page = fetch(
            f"{url}/query",
            where="1=1",
            outFields="*",
            outSR=4326,
            orderByFields=id_field,
            resultOffset=offset,
            resultRecordCount=PAGE_SIZE,
            f="geojson",
        )
        return page["features"]

    with ThreadPoolExecutor(WORKERS) as pool:
        features = [feature for page in pool.map(fetch_page, range(0, count, PAGE_SIZE)) for feature in page]
    if len({feature["properties"][id_field] for feature in features}) != count:
        raise RuntimeError(f"{url}: expected {count} distinct features, got {len(features)}")

    for feature in features:
        for name in date_fields:
            feature["properties"][name] = iso_date(feature["properties"][name])
    with open(output, "w", encoding="utf-8") as file:
        json.dump({"type": "FeatureCollection", "features": features}, file, ensure_ascii=False)
    print(f"Saved {count} features to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("datasets", nargs="*", metavar="dataset", help=f"any of: {', '.join(DATASETS)}")
    args = parser.parse_args()
    if unknown := set(args.datasets) - set(DATASETS):
        parser.error(f"unknown dataset: {', '.join(sorted(unknown))}")
    for name in args.datasets or DATASETS:
        url, file_name = DATASETS[name]
        download(url, HERE / file_name)


if __name__ == "__main__":
    main()

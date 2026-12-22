"""Detect risk locations: rank road segments in Brno by accident danger and draw them on a map.

The danger index of a segment is the severity of its accidents per million vehicle-kilometres
driven on it over the whole accident period. Every accident counts once, for the nearest segment
within 50 m. Short segments and segments with few accidents give unstable values, so they stay in
the output but are not ranked.

Usage (paths default to the repository layout described in the README):
    python dangerous_roads.py [--accidents PATH] [--roads PATH] [--output-dir DIR]
"""

import argparse
from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
from folium.plugins import FastMarkerCluster

from traffic import METRIC_CRS, ROAD_ID, vehicles_per_day

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

MAX_ACCIDENT_DISTANCE_M = 50
MIN_LENGTH_M = 100
MIN_ACCIDENTS = 10
TOP_COUNT = 10

SEVERITY_WEIGHTS = {"usmrceno_os": 10.0, "tezce_zran_os": 5.0, "lehce_zran_os": 1.0}
ATTRIBUTION = (
    '© přispěvatelé <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> | '
    'Nehody: <a href="https://data.brno.cz/">data.brno.cz</a>, CC BY | '
    "Doprava: Brněnské komunikace, data.brno.cz, CC BY-SA"
)
NO_INJURY_SEVERITY = 0.1  # accidents with material damage only still count a little

# Fifths of the ranked segments, from the safest
COLORS = ["#fdbb84", "#fc8d59", "#ef6548", "#d7301f", "#7f0000"]
CLASS_LABELS = ["nejnižší", "nižší", "střední", "vyšší", "nejvyšší"]
NEUTRAL_COLOR = "#8c8c8c"


def load_accidents(path: Path) -> gpd.GeoDataFrame:
    """Load accidents, keeping one row per accident (the source has one row per person involved)."""
    people = gpd.read_file(path)
    accidents = people.drop_duplicates("id_nehody").reset_index(drop=True)
    print(f"Loaded {len(accidents)} accidents ({len(people)} rows)")
    return accidents


def calculate_severity(accidents: pd.DataFrame) -> pd.Series:
    """Weighted injuries plus the material damage relative to the costliest accident (0 to 1)."""
    injuries = accidents[list(SEVERITY_WEIGHTS)] @ list(SEVERITY_WEIGHTS.values())
    damage = accidents["hmotna_skoda_1"]
    return injuries.where(injuries > 0, NO_INJURY_SEVERITY) + damage / max(damage.max(), 1)


def million_vehicle_km(roads: pd.DataFrame, length_km: pd.Series, years: range) -> pd.Series:
    """Distance driven on every segment over ``years``, in millions of vehicle-kilometres."""
    daily = sum(vehicles_per_day(roads, year) for year in years)
    return daily * 365 * length_km / 1e6


def rank_roads(accidents: gpd.GeoDataFrame, roads: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Danger index of every segment, ranked ones first."""
    roads = roads.set_index(ROAD_ID, drop=False).rename_axis(None)
    metric = roads.to_crs(METRIC_CRS)
    years = range(accidents["datum"].dt.year.min(), accidents["datum"].dt.year.max() + 1)

    hits = gpd.sjoin_nearest(
        accidents[["geometry", "severity"]].to_crs(METRIC_CRS),
        metric[["geometry"]],
        max_distance=MAX_ACCIDENT_DISTANCE_M,
    ).sort_values("index_right")
    hits = hits[~hits.index.duplicated()]  # equidistant segments: the lower ID gets the accident
    per_road = hits.groupby("index_right")["severity"].agg(["size", "sum"]).reindex(roads.index, fill_value=0)

    length_km = metric.length / 1000
    exposure = million_vehicle_km(roads, length_km, years)
    result = gpd.GeoDataFrame(
        {
            "road_id": roads[ROAD_ID],
            "source_id": roads["id"],
            "length_km": length_km.round(4),
            "vehicles_per_day": (exposure * 1e6 / (365 * len(years) * length_km)).round(),
            "million_vehicle_km": exposure.round(3),
            "accident_count": per_road["size"],
            "accident_severity": per_road["sum"].round(3),
            "danger_index": (per_road["sum"] / exposure).round(4),
        },
        geometry=roads.geometry,
        crs=roads.crs,
    )
    result["ranked"] = (
        (metric.length >= MIN_LENGTH_M) & (result["accident_count"] >= MIN_ACCIDENTS) & result["danger_index"].notna()
    )
    result = result.sort_values(["ranked", "danger_index"], ascending=False)
    result.insert(0, "rank", pd.Series(range(1, len(result) + 1), index=result.index).where(result["ranked"]))
    result["rank"] = result["rank"].astype("Int64")
    return result.reset_index(drop=True)


def legend_html(bounds: list[float]) -> str:
    def row(color: str, text: str) -> str:
        return (
            f'<div style="margin-bottom:4px"><span style="display:inline-block; width:20px; height:8px; '
            f'background-color:{color}; margin-right:6px"></span>{text}</div>'
        )

    classes = "".join(
        row(color, f"{label} ({number(low)} až {number(high)})")
        for color, label, low, high in zip(COLORS, CLASS_LABELS, bounds[:-1], bounds[1:], strict=True)
    )
    return f"""
    <div style="position: fixed; bottom: 30px; right: 10px; z-index: 1000; background-color: white; color: #222;
                padding: 10px; border: 1px solid grey; border-radius: 5px; max-width: 290px; font-size: 13px">
        <p style="margin:0 0 4px 0"><b>Index nebezpečnosti</b></p>
        <p style="margin:0 0 8px 0">závažnost nehod na milion ujetých vozokilometrů, po pětinách úseků</p>
        {classes}
        {row(NEUTRAL_COLOR, f"nehodnoceno (pod {MIN_LENGTH_M} m nebo méně než {MIN_ACCIDENTS} nehod)")}
        {row("black", f"{TOP_COUNT} nejnebezpečnějších úseků (obrys)")}
    </div>
    """


def number(value: float, decimals: int = 2) -> str:
    """Czech number format: decimal comma, non-breaking space between thousands."""
    return f"{value:,.{decimals}f}".replace(",", "\u00a0").replace(".", ",")


def popup_html(road) -> str:
    rank = f"{road.rank}. nejnebezpečnější" if road.ranked else "nehodnoceno (krátký úsek nebo málo nehod)"
    return f"""
    <div style="min-width:200px">
        <h4>Úsek č. {road.road_id}</h4>
        <p><b>Pořadí:</b> {rank}</p>
        <p><b>Index nebezpečnosti:</b> {number(road.danger_index)}</p>
        <p><b>Počet nehod:</b> {road.accident_count}</p>
        <p><b>Délka:</b> {number(road.length_km)} km</p>
        <p><b>Provoz:</b> {number(road.vehicles_per_day, 0)} vozidel/den</p>
    </div>
    """


# Colours accident markers by severity; runs in the browser for every point.
MARKER_CALLBACK = """
function (row) {
    var color = row[2] >= 5 ? '#b2182b' : (row[2] >= 1 ? '#ef8a62' : '#2166ac');
    var marker = L.circleMarker(new L.LatLng(row[0], row[1]), {radius: 6, color: color, fillOpacity: 0.7});
    marker.bindPopup(row[3]);
    return marker;
}
"""


def draw_map(roads: gpd.GeoDataFrame, accidents: gpd.GeoDataFrame, output_file: Path) -> None:
    ranked = roads[roads["ranked"]]
    bounds = ranked["danger_index"].quantile(np.linspace(0, 1, len(COLORS) + 1)).tolist()

    west, south, east, north = roads.total_bounds
    m = folium.Map(tiles=None, control_scale=True)
    folium.TileLayer(
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attr=ATTRIBUTION, max_zoom=19, control=False
    ).add_to(m)
    m.fit_bounds([[south, west], [north, east]])
    m.get_root().title = "Nebezpečné silnice v Brně"

    top_layer = folium.FeatureGroup(name=f"{TOP_COUNT} nejnebezpečnějších úseků").add_to(m)
    roads_layer = folium.FeatureGroup(name="Úseky silnic").add_to(m)
    accident_layer = folium.FeatureGroup(name="Nehody", show=False).add_to(m)

    # Draw the most dangerous segments last, on top of the others
    for road in roads.iloc[::-1].itertuples():
        line = [[lat, lon] for lon, lat, *_ in road.geometry.coords]
        color = NEUTRAL_COLOR
        if road.ranked:
            color = COLORS[np.searchsorted(bounds[1:-1], road.danger_index)]
            if road.rank <= TOP_COUNT:
                folium.PolyLine(line, color="black", weight=11).add_to(top_layer)
        folium.PolyLine(
            line,
            color=color,
            weight=5 if road.ranked else 3,
            opacity=0.9,
            popup=folium.Popup(popup_html(road), max_width=280),
            tooltip=f"Úsek č. {road.road_id}",
        ).add_to(roads_layer)

    # FastMarkerCluster sends the points as data instead of one JS object per marker,
    # which keeps the HTML small even with tens of thousands of accidents.
    points = accidents.geometry.to_crs("EPSG:4326")
    rows = zip(points.y, points.x, accidents["severity"], accidents["nasledky"].fillna("nehoda"), strict=True)
    FastMarkerCluster([list(row) for row in rows], callback=MARKER_CALLBACK).add_to(accident_layer)

    folium.LayerControl(collapsed=False).add_to(m)
    m.get_root().html.add_child(folium.Element(legend_html(bounds)))
    m.save(output_file)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accidents", type=Path, default=ROOT / "data" / "nehody.geojson")
    parser.add_argument("--roads", type=Path, default=ROOT / "data" / "intenzita.geojson")
    parser.add_argument("--output-dir", type=Path, default=HERE / "output")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    accidents = load_accidents(args.accidents)
    accidents["severity"] = calculate_severity(accidents)
    roads = rank_roads(accidents, gpd.read_file(args.roads)).to_crs("EPSG:4326")

    print(f"{roads['accident_count'].sum()} accidents within {MAX_ACCIDENT_DISTANCE_M} m of a road segment")
    print(f"{roads['ranked'].sum()} of {len(roads)} segments ranked; the most dangerous:")
    print(roads.drop(columns=["geometry", "ranked"]).head(TOP_COUNT).to_string(index=False))

    draw_map(roads, accidents, args.output_dir / "dangerous_roads.html")
    roads.drop(columns="geometry").to_csv(args.output_dir / "dangerous_roads_analysis.csv", index=False)
    roads.to_file(
        args.output_dir / "dangerous_roads_analysis.geojson", driver="GeoJSON", engine="pyogrio", COORDINATE_PRECISION=7
    )
    print(f"Results saved to {args.output_dir}")


if __name__ == "__main__":
    main()

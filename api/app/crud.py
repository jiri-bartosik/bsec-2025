import json

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import schemas
from app.cache import DataCache
from app.cluster_detail import PEDESTRIAN, busiest_hours, cause_label, display_label, top_shares, weekend_share
from app.day_model import day_model_cache

# The dataset has one row per person and repeats the injury counts on each row of an accident, so every
# query first reduces it to distinct accidents. Risk is measured by injury accidents: those with an injury
# or death. The others are mostly hits on parked cars.

HEATMAP_CELL_METRES = 50
HEATMAP_QUERY = text(
    """
    SELECT
        ROUND(AVG(ST_X(geometry))::numeric, 5)::float AS x,
        ROUND(AVG(ST_Y(geometry))::numeric, 5)::float AS y,
        COUNT(*) AS injury_accidents
    FROM (
        SELECT DISTINCT ON (accident)
            COALESCE(id_nehody, -objectid_1) AS accident, geometry, ST_Transform(geometry, 5514) AS metric
        FROM dopravni_nehody
        WHERE geometry IS NOT NULL AND GREATEST(usmrceno_os, tezce_zran_os, lehce_zran_os) > 0
        ORDER BY accident
    ) accidents
    GROUP BY FLOOR(ST_X(metric) / :cell), FLOOR(ST_Y(metric) / :cell)
    ORDER BY injury_accidents, x, y
    """
)

CLUSTERS_QUERY = text(
    """
    WITH injury AS (
        SELECT cluster_id, COUNT(DISTINCT COALESCE(id_nehody, -objectid_1)) AS injury_accidents
        FROM dopravni_nehody
        WHERE cluster_id IS NOT NULL AND GREATEST(usmrceno_os, tezce_zran_os, lehce_zran_os) > 0
        GROUP BY cluster_id
    )
    SELECT
        cluster_id,
        accidents,
        COALESCE(injury_accidents, 0) AS injury_accidents,
        fatalities,
        serious_injuries,
        light_injuries,
        ST_X(centroid) AS centroid_x,
        ST_Y(centroid) AS centroid_y,
        radius,
        CASE WHEN injury_accidents > 0 THEN
            ROUND((100 * CUME_DIST() OVER (ORDER BY COALESCE(injury_accidents, 0) DESC))::numeric, 2)
        END AS rank_percent,
        ST_AsGeoJSON(hull, 6) AS geometry
    FROM clusters LEFT JOIN injury USING (cluster_id)
    ORDER BY cluster_id
    """
)

# The people of an accident may differ in the hour: a known one (0-23) is preferred to unknown (25)
INJURY_ACCIDENTS_QUERY = text(
    """
    SELECT DISTINCT ON (accident)
        COALESCE(id_nehody, -objectid_1) AS accident, datum, hodina, hlavni_pricina, pricina, srazka
    FROM dopravni_nehody
    WHERE cluster_id = :cluster_id AND GREATEST(usmrceno_os, tezce_zran_os, lehce_zran_os) > 0
    ORDER BY accident, hodina, objectid_1
    """
)


def compute_heatmap(db: Session) -> str:
    rows = db.execute(HEATMAP_QUERY, {"cell": HEATMAP_CELL_METRES})
    heatmap = schemas.HeatmapCollection(
        features=[
            schemas.HeatmapFeature(
                geometry=schemas.PointGeometry(coordinates=(x, y)),
                properties=schemas.HeatmapProperties(injury_accidents=count),
            )
            for x, y, count in rows
        ]
    )
    return heatmap.model_dump_json()


def compute_clusters(db: Session) -> dict[int, schemas.ClusterFeature]:
    return {
        row["cluster_id"]: schemas.ClusterFeature(
            geometry=json.loads(row["geometry"]), properties=schemas.ClusterProperties(**row)
        )
        for row in db.execute(CLUSTERS_QUERY).mappings()
    }


heatmap_cache = DataCache(compute_heatmap)  # kept as JSON
clusters_cache = DataCache(compute_clusters)


def get_clusters(db: Session, cluster_id: int | None, min_accidents: int) -> schemas.ClusterCollection:
    return schemas.ClusterCollection(
        features=[
            feature
            for feature in clusters_cache.get(db).values()
            if feature.properties.accidents >= min_accidents and cluster_id in (None, feature.properties.cluster_id)
        ]
    )


def get_cluster_detail(db: Session, cluster_id: int) -> schemas.ClusterDetail | None:
    cluster = clusters_cache.get(db).get(cluster_id)
    period = day_model_cache.get(db)
    if cluster is None or period is None:
        return None
    counts = cluster.properties.model_dump(include=set(schemas.ClusterCounts.model_fields))
    accidents = db.execute(INJURY_ACCIDENTS_QUERY, {"cluster_id": cluster_id}).all()
    return schemas.ClusterDetail(
        **counts,
        pedestrian_injury_accidents=sum(row.srazka == PEDESTRIAN for row in accidents),
        first_year=period.first_day.year,
        last_year=period.last_day.year,
        injury_accidents_per_year=round(counts["injury_accidents"] / period.years, 1),
        causes=top_shares(cause_label(row.hlavni_pricina, row.pricina) for row in accidents if row.pricina),
        collisions=top_shares(display_label(row.srazka) for row in accidents if row.srazka),
        busiest_hours=busiest_hours(row.hodina for row in accidents),
        weekend_share=weekend_share([row.datum.weekday() for row in accidents if row.datum]),
    )

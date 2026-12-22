"""Traffic counts of the city road census (data/intenzita.geojson).

car_YYYY is the number of motor vehicles per 24 h in thousands (trucks included),
truc_YYYY the percentage of trucks and buses among them. A year with both values 0 was not counted.
"""

import numpy as np
import pandas as pd

METRIC_CRS = "EPSG:5514"  # S-JTSK / Krovak East North, distances in metres
ROAD_ID = "ObjectId"


def vehicles_per_day(roads: pd.DataFrame, year: int) -> pd.Series:
    """Traffic on every road in the counted year closest to ``year`` (the earlier on a tie), NaN if never counted."""
    available = np.array(sorted(int(column[4:]) for column in roads.columns if column.startswith("car_")))
    cars = roads[[f"car_{counted_year}" for counted_year in available]].fillna(0).to_numpy(dtype=float)
    trucks = roads[[f"truc_{counted_year}" for counted_year in available]].fillna(0).to_numpy(dtype=float)
    counted = (cars > 0) | (trucks > 0)

    gap = np.where(counted, np.abs(year - available), np.inf)
    closest = cars[np.arange(len(roads)), gap.argmin(axis=1)] * 1000
    return pd.Series(closest, index=roads.index).where(counted.any(axis=1))

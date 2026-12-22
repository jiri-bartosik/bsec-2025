"""Check whether past accidents predict where and when later ones happen: fit on 2010-2019, test on 2020-2023.

Like the map, it uses accidents in which someone was injured or killed; ``--all`` takes every accident.

Places: the city is divided into a square grid. Cells are ranked by their number of accidents in the
training years; the result is the share of later accidents that happened in the top cells.
Two references put it into perspective: the same number of cells picked at random among the
cells with any past accident, and the best possible choice made with knowledge of the test years.

Days: every day gets the factor weekday x month, optionally x rain, relative to the average day; public
holidays count as Sundays.
Accidents became fewer over the years, so predictions are scaled to the total of the test period:
the test is whether the factors tell calm days from busy ones, not whether they know the overall level.

Usage:
    python analysis/evaluate_risk_locations.py [--accidents PATH] [--weather PATH] [--cell METRES]
                                               [--last-train-year YEAR] [--all]
"""

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "api"))
from app.holidays import traffic_weekday  # noqa: E402 - the rule of the app

METRIC_CRS = "EPSG:5514"  # S-JTSK / Krovak East North, distances in metres
TOP_CELLS = (50, 100, 250, 500)
INJURY_COLUMNS = ["usmrceno_os", "tezce_zran_os", "lehce_zran_os"]
RAIN_LIMITS_MM = (1, 5, 10)  # lower bounds of the rain groups; below the first one a day counts as dry


def grid_cells(accidents: pd.DataFrame, cell_size: float) -> pd.Series:
    """Label of the grid cell every accident lies in."""
    points = gpd.GeoSeries.from_xy(accidents["lon"], accidents["lat"], crs="EPSG:4326").to_crs(METRIC_CRS)
    columns = np.floor(points.x / cell_size).astype(int).astype(str)
    rows = np.floor(points.y / cell_size).astype(int).astype(str)
    return pd.Series((columns + "_" + rows).to_numpy(), index=accidents.index)


def evaluate_places(cells: pd.Series, years: pd.Series, last_train_year: int, cell_size: float) -> pd.DataFrame:
    past = cells[years <= last_train_year].value_counts()
    past = past.rename_axis("cell").reset_index(name="count").sort_values(["count", "cell"], ascending=[False, True])
    future = cells[years > last_train_year].value_counts()
    in_past_cells = future.reindex(past["cell"], fill_value=0)
    rows = []
    for top in TOP_CELLS:
        rows.append(
            {
                "cells": top,
                "area_km2": top * cell_size**2 / 1e6,
                "predicted_share": in_past_cells.head(top).sum() / future.sum(),
                "random_share": in_past_cells.mean() * top / future.sum(),
                "best_possible_share": future.head(top).sum() / future.sum(),
            }
        )
    return pd.DataFrame(rows)


def day_factors(daily: pd.Series, train: np.ndarray, rain: pd.Series) -> pd.DataFrame:
    """Factor of every day in ``daily`` for growing sets of information, fitted on the ``train`` days.

    ``daily`` holds the number of accidents of every calendar day, ``rain`` the rainfall in mm (NaN if unknown).
    """
    mean = daily[train].mean()

    def fit(groups: np.ndarray) -> np.ndarray:
        return pd.Series(groups).map(daily[train].groupby(groups[train]).mean() / mean).to_numpy()

    weekday = fit(daily.index.day_of_week.to_numpy())
    month = fit(daily.index.month.to_numpy())
    weekday_month = fit(np.array([traffic_weekday(day.date()) for day in daily.index])) * month

    # Rain: accidents on such days against the number expected on the same weekdays and months
    group = pd.Series(np.searchsorted(RAIN_LIMITS_MM, rain, side="right"), daily.index).where(rain.notna())
    known = train & rain.notna().to_numpy()
    expected = pd.Series(weekday_month * mean, daily.index)
    ratio = daily[known].groupby(group[known]).sum() / expected[known].groupby(group[known]).sum()
    return pd.DataFrame(
        {
            "same every day": 1.0,
            "weekday": weekday,
            "weekday x month": weekday_month,
            "weekday x month x rain": weekday_month * group.map(ratio).fillna(1).to_numpy(),
        },
        index=daily.index,
    )


def poisson_deviance(observed: pd.Series, predicted: pd.Series) -> float:
    """Mean Poisson deviance: the usual error measure for counts, 0 for a perfect prediction."""
    ratio = np.log(observed.where(observed > 0, 1) / predicted)  # the term is 0 on days without an accident
    return 2 * (observed * ratio - (observed - predicted)).mean()


def evaluate_days(daily: pd.Series, factors: pd.DataFrame) -> pd.DataFrame:
    """Error of each column of ``factors``, and accidents per day on the thirds it marks as calm, average and busy.

    ``skill`` is the part of the first column's deviance that the column removes.
    """
    rows = []
    for name, factor in factors.items():
        predicted = factor * daily.sum() / factor.sum()
        row = {
            "prediction": name,
            "mean_error": (daily - predicted).abs().mean(),
            "deviance": poisson_deviance(daily, predicted),
        }
        if factor.nunique() > 1:
            third = np.searchsorted(factor.quantile([1 / 3, 2 / 3]), factor)
            row |= dict(zip(("calm", "average", "busy"), daily.groupby(third).mean(), strict=True))
        rows.append(row)
    result = pd.DataFrame(rows)
    result.insert(3, "skill", 1 - result["deviance"] / result["deviance"].iloc[0])
    return result


def show(table: pd.DataFrame) -> None:
    print(table.to_string(index=False, na_rep="-", float_format=lambda value: f"{value:.3f}"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accidents", type=Path, default=HERE / "cleaned_data.csv.gz")
    parser.add_argument("--weather", type=Path, default=HERE / "weather_data.csv")
    parser.add_argument("--cell", type=float, default=150, help="grid cell size in metres (default: 150)")
    parser.add_argument("--last-train-year", type=int, default=2019)
    parser.add_argument("--all", action="store_true", help="include accidents without an injury")
    args = parser.parse_args()

    # The file has one row per person involved
    accidents = pd.read_csv(args.accidents, parse_dates=["datum"]).drop_duplicates("id_nehody")
    if not args.all:
        accidents = accidents[accidents[INJURY_COLUMNS].sum(axis=1) > 0]
    years = accidents["datum"].dt.year
    trained = (years <= args.last_train_year).sum()
    print(f"Fitted on {trained} accidents up to {args.last_train_year}, tested on {len(years) - trained} later ones")

    print(f"\nPlaces: share of later accidents in the top {args.cell:g} m squares")
    show(evaluate_places(grid_cells(accidents, args.cell), years, args.last_train_year, args.cell))

    days = pd.date_range(accidents["datum"].min(), accidents["datum"].max())
    daily = accidents["datum"].value_counts().reindex(days, fill_value=0)
    rain = pd.read_csv(args.weather, index_col="date", parse_dates=True)["rain_cumulative"].reindex(days)
    train = days.year <= args.last_train_year
    factors = day_factors(daily, train, rain)

    print(f"\nDays: accidents per day on the {(~train).sum()} later days, by predicted third")
    show(evaluate_days(daily[~train], factors.loc[~train].drop(columns="weekday x month x rain")))
    with_rain = ~train & rain.notna().to_numpy()
    if with_rain.any():
        print(f"\nThe same on the {with_rain.sum()} later days with known rain")
        show(evaluate_days(daily[with_rain], factors.loc[with_rain]))


if __name__ == "__main__":
    main()

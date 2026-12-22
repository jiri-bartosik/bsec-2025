from datetime import date as Date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_INTEGER = 2**31 - 1  # PostgreSQL INTEGER; larger values would fail in the database


class ClusterCounts(BaseModel):
    cluster_id: int
    accidents: int = Field(description="All accidents in the cluster, however many people were involved")
    injury_accidents: int = Field(description="Those with an injury or death")
    fatalities: int
    serious_injuries: int
    light_injuries: int
    rank_percent: float | None = Field(
        description="Share of clusters with at least as many injury accidents, in %: 2.0 = among the top 2 %. "
        "Null without injury accidents"
    )


class ClusterProperties(ClusterCounts):
    centroid_x: float
    centroid_y: float
    radius: float = Field(description="Distance from the centroid to the furthest accident of the cluster, in metres")


class ClusterFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any] = Field(description="Convex hull of the cluster's accidents, padded by a few metres")
    properties: ClusterProperties


class ClusterCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[ClusterFeature]


class Share(BaseModel):
    label: str = Field(description="Czech value from the dataset")
    share: float = Field(description="0-1, of the accidents with a known value")


class BusiestHours(BaseModel):
    model_config = ConfigDict(validate_by_name=True)

    from_hour: int = Field(alias="from")
    to_hour: int = Field(alias="to", description="End of the window: 15 to 18 means 15:00-17:59")
    share: float = Field(description="0-1, of the accidents with a known hour")


class ClusterDetail(ClusterCounts):
    """Causes, collisions and times are over the injury accidents."""

    pedestrian_injury_accidents: int
    first_year: int = Field(description="First year of the accident data, the same for all clusters")
    last_year: int = Field(description="Last year of the accident data")
    injury_accidents_per_year: float
    causes: list[Share] = Field(description="The most common; empty for fewer than 5 injury accidents")
    collisions: list[Share] = Field(description="The most common; empty for fewer than 5 injury accidents")
    busiest_hours: BusiestHours | None = Field(description="Null for fewer than 20 injury accidents with a known hour")
    weekend_share: float | None = Field(description="0-1; two days of seven would be 0.29. Null for fewer than 20")


class PointGeometry(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]


class HeatmapProperties(BaseModel):
    injury_accidents: int


class HeatmapFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: PointGeometry
    properties: HeatmapProperties


class HeatmapCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[HeatmapFeature]


class Weather(BaseModel):
    source: Literal["forecast", "recorded", "unknown"]
    temperature_min: float | None = Field(None, description="°C")
    temperature_max: float | None = Field(None, description="°C")
    rain: float | None = Field(None, description="Precipitation of the day in mm")


class Day(BaseModel):
    date: Date
    holiday: str | None = Field(description="Czech name of the public holiday; it counts as a Sunday")
    factor: float = Field(description="weekday x month; 1 = the average number of injury accidents a day")
    weekday_factor: float = Field(description="Sunday's on public holidays")
    month_factor: float
    weather: Weather = Field(description="For information; it does not enter the factor")

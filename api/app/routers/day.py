from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import schemas
from app.database import get_db
from app.day_model import day_model_cache
from app.holidays import holiday_name, traffic_weekday
from app.weather import BRNO_TIME, get_weather

router = APIRouter(tags=["day"], prefix="/day")

FIRST_DAY = date(2010, 1, 1)  # start of the accident data
DAYS_AHEAD = 365


@router.get("", response_model=schemas.Day)
def read_day(
    db: Annotated[Session, Depends(get_db)],
    day: Annotated[date, Query(alias="date", description="From 2010-01-01 to one year ahead")],
):
    """How many injury accidents such a day usually has in the whole city, compared with the average day."""
    if not FIRST_DAY <= day <= datetime.now(BRNO_TIME).date() + timedelta(DAYS_AHEAD):
        raise HTTPException(422, "The date must be between 2010-01-01 and one year from now.")
    model = day_model_cache.get(db)
    if model is None:
        raise HTTPException(503, "The accident data is not loaded yet.")
    weekday, month = model.weekday_factors.get(traffic_weekday(day), 1), model.month_factors.get(day.month, 1)
    return schemas.Day(
        date=day,
        holiday=holiday_name(day),
        factor=round(weekday * month, 3),
        weekday_factor=round(weekday, 3),
        month_factor=round(month, 3),
        weather=get_weather(db, day),
    )

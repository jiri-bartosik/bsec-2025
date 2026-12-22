from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app import crud, schemas
from app.cache import CACHE_SECONDS
from app.database import get_db

router = APIRouter(tags=["heatmap"], prefix="/heatmap")


@router.get("", response_model=schemas.HeatmapCollection)
def read_heatmap(db: Annotated[Session, Depends(get_db)]):
    """Accidents with an injury or death, summed on a 50 m grid."""
    return Response(
        crud.heatmap_cache.get(db),
        media_type="application/json",
        headers={"Cache-Control": f"max-age={CACHE_SECONDS}"},
    )

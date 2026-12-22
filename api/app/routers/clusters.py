from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app import crud, schemas
from app.cache import CACHE_SECONDS
from app.database import get_db

router = APIRouter(tags=["clusters"], prefix="/clusters")


@router.get("", response_model=schemas.ClusterCollection)
def read_clusters(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    cluster_id: Annotated[int | None, Query(ge=0, le=schemas.MAX_INTEGER, description="Only this cluster")] = None,
    min_accidents: Annotated[int, Query(ge=1, le=schemas.MAX_INTEGER)] = 1,
):
    """Accident clusters as GeoJSON polygons with accident and injury counts, for drawing on a map."""
    result = crud.get_clusters(db, cluster_id, min_accidents)
    response.headers["Cache-Control"] = f"max-age={CACHE_SECONDS}"
    return result


@router.get("/{cluster_id}", response_model=schemas.ClusterDetail)
def read_cluster(
    db: Annotated[Session, Depends(get_db)],
    cluster_id: Annotated[int, Path(ge=0, le=schemas.MAX_INTEGER)],
):
    """What to look out for in one cluster: causes, types of collision and the busiest hours."""
    detail = crud.get_cluster_detail(db, cluster_id)
    if detail is None:
        raise HTTPException(404, "There is no such cluster.")
    return detail

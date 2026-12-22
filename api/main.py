import logging
import os
import tomllib
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError, TimeoutError
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers import clusters, day, heatmap

logger = logging.getLogger("uvicorn.error")

with open(Path(__file__).resolve().parent / "pyproject.toml", "rb") as file:
    VERSION = tomllib.load(file)["project"]["version"]

DESCRIPTION = (
    "Where road accidents in Brno concentrate, what to look out for there, and how a day compares with the average."
)
# The built frontend; the default is where the Docker image has it
STATIC_DIR = Path(os.getenv("STATIC_DIR") or Path(__file__).resolve().parent / "static")

app = FastAPI(title="Risk locations in Brno (BSEC 2025)", description=DESCRIPTION, version=VERSION)

app.add_middleware(GZipMiddleware, compresslevel=5)  # the default 9 is slower for hardly any gain
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")],
    allow_methods=["GET"],
    allow_headers=["*"],
)

for router in (heatmap.router, clusters.router, day.router):
    app.include_router(router)


@app.exception_handler(OperationalError)  # database down, or the statement timed out
@app.exception_handler(ProgrammingError)  # tables missing or from an older db/load.py
@app.exception_handler(TimeoutError)  # no free connection in the pool
def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.error("%s failed: %s", request.url.path, error)
    return JSONResponse({"detail": "The database is unavailable or not loaded yet."}, status_code=503)


@app.get("/health")
def read_health(db: Annotated[Session, Depends(get_db)]):
    """200 when the database answers, 503 otherwise."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


if STATIC_DIR.is_dir():  # last, so that it does not hide the API; in development Vite serves the frontend
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))

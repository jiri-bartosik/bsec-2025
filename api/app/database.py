from collections.abc import Iterator
from os import getenv

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

DATABASE_URL = URL.create(
    "postgresql+psycopg2",
    username=getenv("DB_USER", "bsec"),
    password=getenv("DB_PASSWORD"),
    host=getenv("DB_HOST") or getenv("DB_URL", "localhost"),  # DB_URL kept for older .env files
    port=int(getenv("DB_PORT", "5432")),
    database=getenv("DB_NAME", "bsec"),
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 5, "options": "-c statement_timeout=10000"},  # seconds, milliseconds
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

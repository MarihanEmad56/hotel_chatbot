from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
import os

from app.core.config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD

_database_url = os.getenv("DATABASE_URL")
if _database_url:
    # Hosted PostgreSQL providers commonly supply postgres:// URLs.
    if _database_url.startswith("postgres://"):
        _database_url = _database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif _database_url.startswith("postgresql://"):
        _database_url = _database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    DATABASE_URL = make_url(_database_url)
else:
    missing = [name for name, value in {
        "DB_HOST": DB_HOST, "DB_NAME": DB_NAME,
        "DB_USER": DB_USER, "DB_PASSWORD": DB_PASSWORD,
    }.items() if not value]
    if missing:
        raise RuntimeError("Database configuration is incomplete: " + ", ".join(missing))
    DATABASE_URL = URL.create(
        drivername="postgresql+psycopg",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=int(DB_PORT or 5432),
        database=DB_NAME,
    )

engine = create_engine(
    DATABASE_URL,
    # SQL echo can expose customer data and creates substantial log noise.
    echo=os.getenv("SQL_ECHO", "false").strip().lower() == "true",
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "10")),
    connect_args={"connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "5"))},
)

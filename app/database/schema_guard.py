"""Keep the code and the database schema in step.

Deploying new code without running ``alembic upgrade head`` makes every data question fail with
"The concierge is temporarily unavailable" (the ORM selects columns/tables that do not exist yet,
while greetings still work because they never touch the database). On startup this module:

* detects a database that is behind the code,
* applies the (additive) migrations automatically unless ``AUTO_MIGRATE=0``,
* warns when the optional operational data (airports, meal plans, rooms) has not been seeded.

It never prevents the app from starting.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.database.connection import engine

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def _config() -> Config:
    cfg = Config()  # no ini file: avoids alembic reconfiguring the app's logging
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def schema_status() -> tuple[str | None, str | None]:
    """(current revision in the database, head revision in the code)."""
    head = ScriptDirectory.from_config(_config()).get_current_head()
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    return current, head


def ensure_schema_current() -> None:
    try:
        current, head = schema_status()
        if current != head:
            if os.getenv("AUTO_MIGRATE", "1") == "0":
                logger.error(
                    "DATABASE SCHEMA IS BEHIND THE CODE (db=%s, code=%s). Run: alembic upgrade head. "
                    "Until then data questions will fail with 'temporarily unavailable'.", current, head,
                )
                return
            logger.warning("Database schema behind code (db=%s, code=%s): running alembic upgrade head", current, head)
            command.upgrade(_config(), "head")
            logger.warning("Database schema upgraded to %s", head)
        with engine.connect() as connection:
            airports = connection.execute(text("SELECT count(*) FROM hotel_airports")).scalar() or 0
            rooms = connection.execute(text("SELECT count(*) FROM hotel_rooms")).scalar() or 0
            offerings = connection.execute(text("SELECT count(*) FROM hotel_meal_offerings")).scalar() or 0
        if not offerings:
            logger.warning("Meal offerings are empty. Run: python -m app.database.sample_seed_meals_transfers")
        if not airports or not rooms:
            logger.warning(
                "Operational data is empty (airports=%s, rooms=%s). Run: python -m app.database.sample_seed_extended",
                airports, rooms,
            )
    except Exception:
        logger.exception("Schema check failed; continuing without it")

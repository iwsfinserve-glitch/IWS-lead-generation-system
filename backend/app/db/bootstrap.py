"""
Prepare the database at start-up (run before the server: `python -m app.db.bootstrap`).

Why: the migration history cannot build a database from nothing. The first migration (initial_schema) is
empty and later migrations alter tables that were originally created by Base.metadata.create_all(), so
`alembic upgrade head` fails on an empty database (e.g. a new staging or disaster-recovery database).

What it does:
- Empty database (no tables and no alembic_version): create every table from the models, add the standard
  lead sources (which the skipped migrations would otherwise have added), then record the current
  migration head with `alembic stamp head`, so future migrations apply normally.
- Any other database: `alembic upgrade head`, exactly as before.
"""

import asyncio
import logging
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.db.base import Base

logger = logging.getLogger("bootstrap")
ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


async def _existing_tables() -> set[str]:
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.connect() as conn:
            return set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
    finally:
        await engine.dispose()


# Same list as migration k6l7m8n9o0p1 (Referral and Other need a detail in the app).
STANDARD_SOURCES = ("Website", "Referral", "Walk-in", "Phone Enquiry", "Social Media", "Other")


async def _create_all() -> None:
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for name in STANDARD_SOURCES:
                await conn.execute(
                    text(
                        "INSERT INTO lead_sources (name, priority, created_at) "
                        "SELECT CAST(:name AS VARCHAR), 'medium', CURRENT_TIMESTAMP "
                        "WHERE NOT EXISTS (SELECT 1 FROM lead_sources WHERE lower(name) = lower(CAST(:name AS VARCHAR)))"
                    ),
                    {"name": name},
                )
    finally:
        await engine.dispose()


def main() -> str:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent / "migrations"))
    tables = asyncio.run(_existing_tables())
    if not tables:
        logger.warning("Empty database: creating all tables from the models and stamping the migration head.")
        asyncio.run(_create_all())
        command.stamp(cfg, "head")
        return "created"
    command.upgrade(cfg, "head")
    return "upgraded"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print(f"database bootstrap: {main()}")

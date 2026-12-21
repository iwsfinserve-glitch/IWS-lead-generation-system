"""
test_bootstrap.py — app.db.bootstrap can build an empty database.

`alembic upgrade head` cannot create a database from nothing (the first migration is empty and later ones
alter existing tables), so start-up uses app.db.bootstrap: empty database -> create all tables and stamp
the migration head. (The "existing database -> alembic upgrade head" path uses PostgreSQL-only migrations
and was checked on PostgreSQL separately.)
"""

import sqlite3

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.config import settings
from app.db import bootstrap


def test_empty_database_is_created_and_stamped(tmp_path, monkeypatch):
    db_file = tmp_path / "fresh.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")

    assert bootstrap.main() == "created"

    con = sqlite3.connect(db_file)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    version = con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    task_cols = {r[1] for r in con.execute("PRAGMA table_info(tasks)")}
    sources = {r[0] for r in con.execute("SELECT name FROM lead_sources")}
    con.close()

    head = ScriptDirectory.from_config(Config(str(bootstrap.ALEMBIC_INI))).get_current_head()
    assert {"users", "leads", "tasks", "lead_sources", "alembic_version"} <= tables
    assert version == head
    assert {"lead_id", "priority", "cancel_reason"} <= task_cols
    # the standard sources the skipped migrations would have added
    assert set(bootstrap.STANDARD_SOURCES) <= sources

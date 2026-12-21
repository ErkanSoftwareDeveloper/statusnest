import sqlite3
from contextlib import closing

import sqlalchemy
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.db.session import engine


def test_api_uses_test_database_without_logging_parameters():
    assert engine.url.drivername == "sqlite+aiosqlite"
    assert engine.url.database == ":memory:"
    assert not engine.echo


def test_alembic_uses_configured_database(tmp_path, monkeypatch):
    database = tmp_path / "migrations.db"
    url = f"sqlite:///{database}"
    monkeypatch.setenv("DATABASE_SYNC_URL", url)
    create_engine = sqlalchemy.create_engine

    def local_engine(target, **kwargs):
        assert str(target) == url
        return create_engine(target, **kwargs)

    monkeypatch.setattr(sqlalchemy, "create_engine", local_engine)
    config = Config("alembic.ini")
    head = ScriptDirectory.from_config(config).get_current_head()

    # Stamp only. The migrations themselves use MySQL-specific defaults.
    command.stamp(config, "head")

    with closing(sqlite3.connect(database)) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version == (head,)

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.core.config import get_settings
from creator_workspace.core.paths import ensure_data_directories
from creator_workspace.db.base import Base


def create_sqlite_engine(database_path: Path | None = None) -> Engine:
    path = database_path or get_settings().database_path
    ensure_data_directories(path.parent.parent)
    engine = create_engine(f"sqlite:///{path.as_posix()}", future=True)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def initialize_database(engine: Engine) -> None:
    from creator_workspace.db import models  # noqa: F401

    Base.metadata.create_all(engine)
    from creator_workspace.services.search_service import SearchService

    SearchService.ensure_schema(engine)


def migrate_database(database_path: Path) -> None:
    """Upgrade new or existing first-round databases to the current Alembic head."""
    from alembic import command
    from alembic.config import Config

    ensure_data_directories(database_path.parent.parent)
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parent / "migrations")
    )
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    engine = create_sqlite_engine(database_path)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    if "inbox_items" in tables and "alembic_version" not in tables:
        command.stamp(config, "d0d79561d67a")
    command.upgrade(config, "head")


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

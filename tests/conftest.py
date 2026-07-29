from pathlib import Path

import pytest

from creator_workspace.db.session import create_sqlite_engine, initialize_database, make_session_factory
from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.job_service import JobService


@pytest.fixture
def services(tmp_path: Path):
    engine = create_sqlite_engine(tmp_path / "data" / "database" / "test.db")
    initialize_database(engine)
    factory = make_session_factory(engine)
    yield InboxService(factory, tmp_path / "data"), JobService(factory), engine
    engine.dispose()


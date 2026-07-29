from sqlalchemy import inspect

from creator_workspace.db.session import create_sqlite_engine, initialize_database, make_session_factory
from creator_workspace.services.inbox_service import InboxService


def test_database_creates_required_tables(services):
    _inbox, _jobs, engine = services
    tables = set(inspect(engine).get_table_names())
    assert {
        "inbox_items",
        "ideas",
        "projects",
        "tasks",
        "project_idea_links",
        "idea_links",
        "annotations",
        "background_jobs",
        "app_settings",
        "media_assets",
        "project_media_links",
        "source_documents",
        "note_fragments",
    } <= tables


def test_inbox_data_persists_after_engine_restart(tmp_path):
    database_path = tmp_path / "data" / "database" / "persistent.db"
    first_engine = create_sqlite_engine(database_path)
    initialize_database(first_engine)
    first_service = InboxService(make_session_factory(first_engine), tmp_path / "data")
    created = first_service.create_text("重启测试", "内容应持久保存")
    first_engine.dispose()

    second_engine = create_sqlite_engine(database_path)
    second_service = InboxService(make_session_factory(second_engine), tmp_path / "data")
    restored = second_service.get(created.id)
    assert restored is not None
    assert restored.raw_text == "内容应持久保存"
    second_engine.dispose()

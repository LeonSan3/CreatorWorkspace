from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from creator_workspace.db.session import migrate_database


def test_second_round_migration_upgrades_old_database_without_losing_transcript(tmp_path: Path):
    database_path = tmp_path / "data" / "database" / "old.db"
    database_path.parent.mkdir(parents=True)
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).parents[1] / "src" / "creator_workspace" / "db" / "migrations"),
    )
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    command.upgrade(config, "d0d79561d67a")
    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO inbox_items "
                "(content_type,title,transcript,source,status,transcription_status,analysis_status,created_at,updated_at) "
                "VALUES ('audio','旧录音','旧版转录','manual','unprocessed','pending','not_started',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
    engine.dispose()

    migrate_database(database_path)
    upgraded = create_engine(f"sqlite:///{database_path.as_posix()}")
    columns = {column["name"] for column in inspect(upgraded).get_columns("inbox_items")}
    tables = set(inspect(upgraded).get_table_names())
    with upgraded.connect() as connection:
        row = connection.execute(
            text("SELECT transcript, transcript_raw, transcription_status FROM inbox_items")
        ).one()
    assert {"transcript_raw", "transcript_edited", "transcription_error"} <= columns
    assert {"source_documents", "note_fragments"} <= tables
    assert {"ai_call_logs", "search_index"} <= tables
    assert row.transcript == "旧版转录"
    assert row.transcript_raw == "旧版转录"
    assert row.transcription_status == "not_requested"
    upgraded.dispose()

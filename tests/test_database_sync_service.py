from pathlib import Path
import sqlite3

from sqlalchemy import text

from creator_workspace.db.session import session_scope
from creator_workspace.services.database_sync_service import (
    DatabaseSyncService,
    update_env_paths,
)


def test_database_push_and_pull_round_trip(services, tmp_path: Path):
    inbox, _jobs, engine = services
    local_database = tmp_path / "data" / "database" / "test.db"
    sync_dir = tmp_path / "Google Drive" / "CreatorWorkspace"
    service = DatabaseSyncService(engine, local_database)

    inbox.create_text("本地版本", "push content")
    pushed = service.push(sync_dir)
    assert pushed.destination == sync_dir / "creator_workspace.db"

    inbox.create_text("稍后创建", "must disappear after pull")
    pulled = service.pull(sync_dir)
    assert pulled.backup and pulled.backup.exists()

    with session_scope(inbox.session_factory) as session:
        titles = set(session.execute(text("SELECT title FROM inbox_items")).scalars())
    assert "本地版本" in titles
    assert "稍后创建" not in titles


def test_database_pull_rejects_non_database(services, tmp_path: Path):
    inbox, _jobs, engine = services
    sync_dir = tmp_path / "Drive"
    sync_dir.mkdir()
    (sync_dir / "creator_workspace.db").write_text("not sqlite", encoding="utf-8")
    service = DatabaseSyncService(engine, tmp_path / "data" / "database" / "test.db")

    try:
        service.pull(sync_dir)
    except ValueError as exc:
        assert "SQLite" in str(exc)
    else:
        raise AssertionError("invalid cloud file should be rejected")


def test_bidirectional_sync_detects_direction_and_preserves_conflicts(services, tmp_path: Path):
    inbox, _jobs, engine = services
    local_database = tmp_path / "data" / "database" / "test.db"
    sync_dir = tmp_path / "Drive"
    service = DatabaseSyncService(engine, local_database)
    inbox.create_text("初始", "base")

    assert service.sync(sync_dir).status == "pushed"
    cloud = sync_dir / "creator_workspace.db"
    database = sqlite3.connect(cloud)
    try:
        database.execute(
            "INSERT INTO inbox_items (content_type, title, raw_text, source, status, transcription_status, analysis_status, created_at, updated_at) "
            "VALUES ('text', '云端更新', 'cloud', 'manual', 'unprocessed', 'not_requested', 'not_requested', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        database.commit()
    finally:
        database.close()
    assert service.sync(sync_dir).status == "pulled"

    inbox.create_text("仅本地更新", "local")
    assert service.sync(sync_dir).status == "pushed"

    inbox.create_text("本地冲突", "local conflict")
    database = sqlite3.connect(cloud)
    try:
        database.execute(
            "INSERT INTO inbox_items (content_type, title, raw_text, source, status, transcription_status, analysis_status, created_at, updated_at) "
            "VALUES ('text', '云端冲突', 'cloud conflict', 'manual', 'unprocessed', 'not_requested', 'not_requested', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        database.commit()
    finally:
        database.close()
    result = service.sync(sync_dir)
    assert result.status == "conflict"
    assert result.local_conflict_copy and result.local_conflict_copy.exists()
    assert result.cloud_conflict_copy and result.cloud_conflict_copy.exists()


def test_update_env_paths_preserves_other_settings(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("WHISPER_DEVICE=cpu\n", encoding="utf-8")
    update_env_paths(tmp_path / "local.db", tmp_path / "Drive", env)
    content = env.read_text(encoding="utf-8")
    assert "WHISPER_DEVICE=cpu" in content
    assert "CREATOR_WORKSPACE_DATABASE_PATH=" in content
    assert "CREATOR_WORKSPACE_DATABASE_SYNC_DIR=" in content


def test_conflict_compare_merge_and_adopt_preserves_both_versions(services, tmp_path: Path):
    inbox, _jobs, engine = services
    local_database = tmp_path / "data" / "database" / "test.db"
    sync_dir = tmp_path / "Drive"
    service = DatabaseSyncService(engine, local_database)
    inbox.create_text("共同基础", "base")
    service.push(sync_dir)

    # Both sides create ID 2 independently: the merge must remap one instead of overwriting it.
    inbox.create_text("本地保留内容", "local version")
    cloud = sqlite3.connect(sync_dir / "creator_workspace.db")
    try:
        cloud.execute(
            "INSERT INTO inbox_items (content_type,title,raw_text,source,status,transcription_status,analysis_status,created_at,updated_at) "
            "VALUES ('text','云端保留内容','cloud version','manual','unprocessed','not_requested','not_requested',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
        )
        cloud.commit()
    finally:
        cloud.close()

    conflict = service.sync(sync_dir)
    comparison = service.compare_conflicts(conflict.local_conflict_copy, conflict.cloud_conflict_copy)
    assert comparison.different >= 1
    merged = service.merge_conflicts(conflict.local_conflict_copy, conflict.cloud_conflict_copy)
    assert merged.output.exists() and merged.duplicated >= 1
    database = sqlite3.connect(merged.output)
    try:
        titles = {row[0] for row in database.execute("SELECT title FROM inbox_items")}
        assert {"共同基础", "本地保留内容", "云端保留内容"} <= titles
        assert database.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert list(database.execute("PRAGMA foreign_key_check")) == []
    finally:
        database.close()

    installed = service.adopt_merged(merged.output, sync_dir)
    assert installed.backup and installed.backup.exists()
    database = sqlite3.connect(sync_dir / "creator_workspace.db")
    try:
        assert {"本地保留内容", "云端保留内容"} <= {row[0] for row in database.execute("SELECT title FROM inbox_items")}
    finally:
        database.close()

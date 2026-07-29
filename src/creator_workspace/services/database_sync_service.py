from __future__ import annotations

import os
import json
import shutil
import sqlite3
import time
from hashlib import sha256
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import Engine


@dataclass(frozen=True)
class DatabaseSyncResult:
    source: Path
    destination: Path
    backup: Path | None = None


@dataclass(frozen=True)
class BidirectionalSyncResult:
    status: str
    message: str
    local_conflict_copy: Path | None = None
    cloud_conflict_copy: Path | None = None


class DatabaseSyncService:
    """Create and restore consistent SQLite snapshots in a synced folder."""

    CLOUD_FILENAME = "creator_workspace.db"

    def __init__(self, engine: Engine, database_path: Path):
        self.engine = engine
        self.database_path = database_path.resolve()

    @property
    def state_path(self) -> Path:
        return self.database_path.parent / ".creator-workspace-sync.json"

    @staticmethod
    def cloud_database_path(sync_dir: Path) -> Path:
        return sync_dir.expanduser().resolve() / DatabaseSyncService.CLOUD_FILENAME

    def push(self, sync_dir: Path) -> DatabaseSyncResult:
        destination = self.cloud_database_path(sync_dir)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".db.tmp")
        if temporary.exists():
            temporary.unlink()
        try:
            self._snapshot_local(temporary)
            self._validate(temporary)
            self._replace_with_retry(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        self._write_state(self._logical_hash(destination))
        return DatabaseSyncResult(self.database_path, destination)

    def pull(self, sync_dir: Path) -> DatabaseSyncResult:
        source = self.cloud_database_path(sync_dir)
        if not source.is_file():
            raise FileNotFoundError(f"云端数据库不存在：{source}")
        self._validate(source)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = self.database_path.parent / f"creator_workspace-before-pull-{stamp}.db"
        temporary = self.database_path.with_suffix(".db.pull.tmp")
        shutil.copy2(source, temporary)
        self._validate(temporary)
        if self.database_path.exists():
            self._snapshot_local(backup)
        self.engine.dispose()
        try:
            self._replace_with_retry(temporary, self.database_path)
        finally:
            temporary.unlink(missing_ok=True)
        self._write_state(self._logical_hash(self.database_path))
        return DatabaseSyncResult(source, self.database_path, backup if backup.exists() else None)

    def sync(self, sync_dir: Path) -> BidirectionalSyncResult:
        """Synchronize when one side changed; preserve both copies on divergence."""
        sync_dir = sync_dir.expanduser().resolve()
        cloud = self.cloud_database_path(sync_dir)
        if not cloud.exists():
            self.push(sync_dir)
            return BidirectionalSyncResult("pushed", "云端尚无数据库，已上传本地版本")

        self._validate(cloud)
        local_hash = self._logical_hash(self.database_path)
        cloud_hash = self._logical_hash(cloud)
        base_hash = self._read_state()
        if local_hash == cloud_hash:
            self._write_state(local_hash)
            return BidirectionalSyncResult("unchanged", "本地与云端内容一致，无需同步")
        if base_hash and local_hash == base_hash:
            self.pull(sync_dir)
            return BidirectionalSyncResult("pulled", "仅云端发生变化，已更新本地数据库")
        if base_hash and cloud_hash == base_hash:
            self.push(sync_dir)
            return BidirectionalSyncResult("pushed", "仅本地发生变化，已更新云端数据库")

        conflict_dir = sync_dir / "conflicts"
        conflict_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        local_copy = conflict_dir / f"creator_workspace-local-{stamp}.db"
        cloud_copy = conflict_dir / f"creator_workspace-cloud-{stamp}.db"
        self._snapshot_local(local_copy)
        shutil.copy2(cloud, cloud_copy)
        return BidirectionalSyncResult(
            "conflict",
            "本地和云端都发生了变化，已保留两个冲突副本",
            local_copy,
            cloud_copy,
        )

    def _snapshot_local(self, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self.engine.connect() as connection:
            source = connection.connection.driver_connection
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()

    def _read_state(self) -> str | None:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            value = data.get("last_synced_hash")
            return value if isinstance(value, str) else None
        except (FileNotFoundError, ValueError, OSError):
            return None

    def _write_state(self, content_hash: str) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"last_synced_hash": content_hash}, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, self.state_path)

    @staticmethod
    def _replace_with_retry(source: Path, destination: Path) -> None:
        for attempt in range(5):
            try:
                os.replace(source, destination)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.1 * (attempt + 1))

    @staticmethod
    def _logical_hash(path: Path) -> str:
        database = sqlite3.connect(path)
        digest = sha256()
        try:
            for statement in database.iterdump():
                digest.update(statement.encode("utf-8"))
                digest.update(b"\n")
        finally:
            database.close()
        return digest.hexdigest()

    @staticmethod
    def _validate(path: Path) -> None:
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
            database = sqlite3.connect(uri, uri=True)
            try:
                result = database.execute("PRAGMA quick_check").fetchone()
                tables = database.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='inbox_items'"
                ).fetchone()
            finally:
                database.close()
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"不是有效的 SQLite 数据库：{path}") from exc
        if not result or result[0] != "ok" or not tables:
            raise ValueError(f"数据库完整性或版本信息无效：{path}")


def update_env_paths(database_path: Path, sync_dir: Path, env_path: Path | None = None) -> Path:
    """Persist startup-critical paths outside the database itself."""
    target = (env_path or Path.cwd() / ".env").resolve()
    values = {
        "CREATOR_WORKSPACE_DATABASE_PATH": database_path.expanduser().resolve().as_posix(),
        "CREATOR_WORKSPACE_DATABASE_SYNC_DIR": sync_dir.expanduser().resolve().as_posix(),
    }
    lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    output: list[str] = []
    found: set[str] = set()
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key in values:
            output.append(f'{key}="{values[key]}"')
            found.add(key)
        else:
            output.append(line)
    output.extend(f'{key}="{value}"' for key, value in values.items() if key not in found)
    target.write_text("\n".join(output) + "\n", encoding="utf-8")
    return target

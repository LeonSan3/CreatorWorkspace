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


@dataclass(frozen=True)
class MergeComparison:
    local_only: int
    cloud_only: int
    different: int
    identical: int
    by_table: dict[str, dict[str, int]]


@dataclass(frozen=True)
class MergeResult:
    output: Path
    inserted: int
    duplicated: int
    skipped: int
    comparison: MergeComparison


class DatabaseSyncService:
    """Create and restore consistent SQLite snapshots in a synced folder."""

    CLOUD_FILENAME = "creator_workspace.db"
    MERGE_TABLES = (
        "source_documents", "segmentation_batches", "note_fragments", "inbox_items",
        "ideas", "projects", "project_scenes", "storyboard_shots", "scene_references",
        "tasks", "media_assets", "annotations", "idea_links", "project_idea_links",
        "project_media_links",
    )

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

    def compare_conflicts(self, local_copy: Path, cloud_copy: Path) -> MergeComparison:
        self._validate(local_copy); self._validate(cloud_copy)
        local=sqlite3.connect(local_copy); cloud=sqlite3.connect(cloud_copy)
        try:
            local.row_factory=sqlite3.Row; cloud.row_factory=sqlite3.Row
            common=self._merge_tables(local,cloud); totals={"local_only":0,"cloud_only":0,"different":0,"identical":0}; by_table={}
            for table in common:
                pk=self._primary_key_columns(local,table)
                if not pk: continue
                left={tuple(row[x] for x in pk):row for row in local.execute(f'SELECT * FROM "{table}"')}
                right={tuple(row[x] for x in pk):row for row in cloud.execute(f'SELECT * FROM "{table}"')}
                counts={"local_only":len(left.keys()-right.keys()),"cloud_only":len(right.keys()-left.keys()),"different":0,"identical":0}
                for key in left.keys() & right.keys():
                    bucket="identical" if self._row_content(left[key])==self._row_content(right[key]) else "different";counts[bucket]+=1
                by_table[table]=counts
                for key,value in counts.items(): totals[key]+=value
            return MergeComparison(**totals,by_table=by_table)
        finally: local.close();cloud.close()

    def merge_conflicts(self, local_copy: Path, cloud_copy: Path, output: Path | None=None) -> MergeResult:
        comparison=self.compare_conflicts(local_copy,cloud_copy)
        stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output=(output or local_copy.parent/f"creator_workspace-merged-{stamp}.db").resolve()
        if output in {local_copy.resolve(),cloud_copy.resolve()}: raise ValueError("合并输出不能覆盖原始冲突副本")
        temporary=output.with_suffix(".db.tmp"); temporary.unlink(missing_ok=True); output.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(local_copy,temporary)
        merged=sqlite3.connect(temporary); cloud=sqlite3.connect(cloud_copy)
        inserted=duplicated=skipped=0
        try:
            merged.row_factory=sqlite3.Row;cloud.row_factory=sqlite3.Row;merged.execute("PRAGMA foreign_keys=OFF")
            tables=self._merge_tables(merged,cloud); mappings:dict[tuple[str,object],object]={}; planned={}
            # Allocate stable new integer IDs before rewriting any foreign keys.
            for table in tables:
                pk=self._primary_key_columns(merged,table)
                if len(pk)!=1:continue
                column=pk[0]; info={r[1]:r for r in merged.execute(f'PRAGMA table_info("{table}")')}; is_integer="INT" in str(info[column][2]).upper()
                if not is_integer:continue
                existing={r[0] for r in merged.execute(f'SELECT "{column}" FROM "{table}"')}; next_id=(max((x for x in existing if isinstance(x,int)),default=0)+1)
                local_rows={r[column]:r for r in merged.execute(f'SELECT * FROM "{table}"')}
                for row in cloud.execute(f'SELECT * FROM "{table}"'):
                    old=row[column]
                    if old not in local_rows:mappings[(table,old)]=old
                    elif self._row_content(local_rows[old])==self._row_content(row):mappings[(table,old)]=old
                    else:
                        while next_id in existing:next_id+=1
                        mappings[(table,old)]=next_id;existing.add(next_id);next_id+=1
                planned[table]=local_rows
            for table in tables:
                columns=[r[1] for r in merged.execute(f'PRAGMA table_info("{table}")')];pk=self._primary_key_columns(merged,table);foreign={r[3]:(r[2],r[4]) for r in merged.execute(f'PRAGMA foreign_key_list("{table}")')}
                local_rows={tuple(r[x] for x in pk):r for r in merged.execute(f'SELECT * FROM "{table}"')} if pk else {}
                for source in cloud.execute(f'SELECT * FROM "{table}"'):
                    original_key=tuple(source[x] for x in pk);values={name:source[name] for name in columns}
                    if len(pk)==1 and (table,source[pk[0]]) in mappings:values[pk[0]]=mappings[(table,source[pk[0]])]
                    for column,(parent,parent_column) in foreign.items():
                        old=values[column]
                        if old is not None and parent_column in self._primary_key_columns(merged,parent):values[column]=mappings.get((parent,old),old)
                    new_key=tuple(values[x] for x in pk)
                    if new_key in local_rows and self._row_content(local_rows[new_key])==self._row_content(source):skipped+=1;continue
                    if len(pk)==1 and new_key==original_key and original_key in local_rows:skipped+=1;continue
                    values=self._resolve_unique_collisions(merged,table,values,pk)
                    placeholders=','.join('?' for _ in columns);names=','.join(f'"{x}"' for x in columns)
                    try:
                        merged.execute(f'INSERT INTO "{table}" ({names}) VALUES ({placeholders})',[values[x] for x in columns]);inserted+=1
                        if len(pk)==1 and values[pk[0]]!=source[pk[0]]:duplicated+=1
                    except sqlite3.IntegrityError:
                        skipped+=1
            violations=list(merged.execute("PRAGMA foreign_key_check"))
            if violations:raise ValueError(f"合并后存在 {len(violations)} 个关联完整性问题，未生成结果")
            merged.commit()
        except Exception:
            merged.rollback();merged.close();cloud.close();temporary.unlink(missing_ok=True);raise
        else:merged.close();cloud.close()
        self._validate(temporary);os.replace(temporary,output)
        return MergeResult(output,inserted,duplicated,skipped,comparison)

    def adopt_merged(self, merged_path: Path, sync_dir: Path) -> DatabaseSyncResult:
        self._validate(merged_path);stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f");backup=self.database_path.parent/f"creator_workspace-before-merge-{stamp}.db";self._snapshot_local(backup)
        temporary=self.database_path.with_suffix(".db.merge.tmp");shutil.copy2(merged_path,temporary);self._validate(temporary);self.engine.dispose()
        try:self._replace_with_retry(temporary,self.database_path)
        finally:temporary.unlink(missing_ok=True)
        destination=self.cloud_database_path(sync_dir);cloud_temp=destination.with_suffix(".db.merge.tmp");shutil.copy2(merged_path,cloud_temp);self._replace_with_retry(cloud_temp,destination);self._write_state(self._logical_hash(self.database_path))
        return DatabaseSyncResult(merged_path,self.database_path,backup)

    @classmethod
    def _merge_tables(cls,left, right):
        def names(db):return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        common=names(left)&names(right);return [x for x in cls.MERGE_TABLES if x in common]

    @staticmethod
    def _primary_key_columns(db,table):return [r[1] for r in sorted(db.execute(f'PRAGMA table_info("{table}")'),key=lambda x:x[5]) if r[5]]

    @staticmethod
    def _row_content(row):return tuple((key,row[key]) for key in row.keys() if key not in {"created_at","updated_at"})

    @staticmethod
    def _resolve_unique_collisions(db,table,values,pk):
        info={r[1]:r for r in db.execute(f'PRAGMA table_info("{table}")')}
        for index in db.execute(f'PRAGMA index_list("{table}")'):
            if not index[2]:continue
            columns=[r[2] for r in db.execute(f'PRAGMA index_info("{index[1]}")')]
            if not columns or set(columns)==set(pk) or any(values.get(x) is None for x in columns):continue
            where=" AND ".join(f'"{x}" IS ?' for x in columns)
            if db.execute(f'SELECT 1 FROM "{table}" WHERE {where} LIMIT 1',[values[x] for x in columns]).fetchone():
                nullable=next((x for x in columns if not info[x][3]),None)
                if nullable:values[nullable]=None
                else:
                    text_column=next((x for x in columns if "CHAR" in str(info[x][2]).upper() or "TEXT" in str(info[x][2]).upper()),None)
                    if not text_column:raise ValueError(f"{table} 唯一字段冲突无法安全复制")
                    values[text_column]=f"{values[text_column]}-cloud-copy-{int(time.time())}"
        return values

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

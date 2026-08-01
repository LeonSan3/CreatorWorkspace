from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import InboxItem
from creator_workspace.db.session import session_scope


@dataclass
class FolderImportResult:
    imported_ids: list[int] = field(default_factory=list)
    audio_count: int = 0
    text_count: int = 0
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class InboxService:
    AUDIO_SUFFIXES={".mp3",".wav",".m4a",".flac",".aac",".ogg",".opus",".wma",".aiff"}
    TEXT_SUFFIXES={".txt",".md",".markdown"}
    def __init__(self, session_factory: sessionmaker[Session], data_dir: Path):
        self.session_factory = session_factory
        self.data_dir = data_dir

    def create_text(self, title: str, raw_text: str) -> InboxItem:
        title = title.strip() or raw_text.strip()[:60] or "未命名文本"
        with session_scope(self.session_factory) as session:
            item = InboxItem(content_type="text", title=title, raw_text=raw_text, source="manual")
            session.add(item)
            session.flush()
            return item

    def import_audio(self, source_path: Path, *, copy_file: bool = True) -> InboxItem:
        source_path = source_path.resolve()
        if not source_path.is_file() or source_path.stat().st_size == 0:
            raise ValueError("音频文件不存在或为空")
        destination = source_path
        if copy_file:
            audio_dir = self.data_dir / "inbox" / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            destination = audio_dir / f"{uuid.uuid4().hex}_{source_path.name}"
            shutil.copy2(source_path, destination)
        with session_scope(self.session_factory) as session:
            item = InboxItem(
                content_type="audio",
                title=source_path.stem,
                audio_path=str(destination),
                source="local_import",
                transcription_status="not_requested",
            )
            session.add(item)
            session.flush()
            return item

    def import_folder(self, folder: Path, *, recursive: bool = True, copy_audio: bool = True) -> FolderImportResult:
        folder=folder.resolve()
        if not folder.is_dir(): raise ValueError("选择的导入目录不存在")
        result=FolderImportResult(); files=folder.rglob("*") if recursive else folder.glob("*")
        for path in sorted((x for x in files if x.is_file()),key=lambda x:str(x).casefold()):
            try:
                suffix=path.suffix.lower()
                if suffix in self.AUDIO_SUFFIXES:
                    item=self.import_audio(path,copy_file=copy_audio);result.imported_ids.append(item.id);result.audio_count+=1
                elif suffix in self.TEXT_SUFFIXES:
                    text=path.read_text(encoding="utf-8-sig")
                    if not text.strip():result.skipped.append(f"{path.name}（空文件）");continue
                    item=self.create_text(path.stem,text);result.imported_ids.append(item.id);result.text_count+=1
                else:result.skipped.append(path.name)
            except (OSError,UnicodeError,ValueError) as exc:result.errors.append(f"{path.name}: {exc}")
        return result

    def list_items(self, *, include_deleted: bool = False) -> list[InboxItem]:
        with session_scope(self.session_factory) as session:
            statement = select(InboxItem).order_by(InboxItem.created_at.desc())
            if not include_deleted:
                statement = statement.where(InboxItem.status != "deleted")
            return list(session.scalars(statement))

    def get(self, item_id: int) -> InboxItem | None:
        with session_scope(self.session_factory) as session:
            return session.get(InboxItem, item_id)

    def archive(self, item_id: int) -> InboxItem:
        return self._set_status(item_id, "archived", archived_at=self._now())

    def delete(self, item_id: int) -> InboxItem:
        return self._set_status(item_id, "deleted", deleted_at=self._now())

    def delete_many(self, item_ids: list[int]) -> int:
        unique_ids = list(dict.fromkeys(item_ids))
        if not unique_ids:
            return 0
        with session_scope(self.session_factory) as session:
            items = list(session.scalars(select(InboxItem).where(InboxItem.id.in_(unique_ids))))
            now = self._now()
            for item in items:
                item.status = "deleted"
                item.deleted_at = now
            return len(items)

    def set_transcription_state(
        self, item_id: int, status: str, *, error: str | None = None
    ) -> InboxItem:
        return self._update(
            item_id, transcription_status=status, transcription_error=error
        )

    def save_transcription_result(
        self,
        item_id: int,
        *,
        text: str,
        detected_language: str | None,
        duration_seconds: float | None,
    ) -> InboxItem:
        if not text.strip():
            raise ValueError("转写结果为空")
        return self._update(
            item_id,
            transcript=text,
            transcript_raw=text,
            transcript_edited=None,
            detected_language=detected_language,
            audio_duration_seconds=duration_seconds,
            transcription_status="completed",
            transcription_error=None,
        )

    def save_edited_transcript(self, item_id: int, text: str) -> InboxItem:
        return self._update(item_id, transcript_edited=text)

    def restore_original_transcript(self, item_id: int) -> InboxItem:
        return self._update(item_id, transcript_edited=None)

    def set_analysis_state(
        self, item_id: int, status: str, *, error: str | None = None
    ) -> InboxItem:
        return self._update(item_id, analysis_status=status, analysis_error=error)

    def save_summary(self, item_id: int, summary: str) -> InboxItem:
        return self._update(
            item_id, summary=summary, analysis_status="completed", analysis_error=None
        )

    def _set_status(self, item_id: int, status: str, **values: object) -> InboxItem:
        return self._update(item_id, status=status, **values)

    def _update(self, item_id: int, **values: object) -> InboxItem:
        with session_scope(self.session_factory) as session:
            item = session.get(InboxItem, item_id)
            if item is None:
                raise LookupError(f"Inbox item {item_id} does not exist")
            for key, value in values.items():
                setattr(item, key, value)
            session.flush()
            return item

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

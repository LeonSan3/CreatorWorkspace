from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import InboxItem
from creator_workspace.db.session import session_scope


class InboxService:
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

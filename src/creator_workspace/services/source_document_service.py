from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import SourceDocument
from creator_workspace.db.session import session_scope


class SourceDocumentService:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    @staticmethod
    def normalize_content(content: str) -> str:
        content = content.replace("\r\n", "\n").replace("\r", "\n").strip()
        return re.sub(r"\s+", " ", content)

    @classmethod
    def content_hash(cls, content: str) -> str:
        return hashlib.sha256(cls.normalize_content(content).encode("utf-8")).hexdigest()

    def create(
        self,
        *,
        title: str,
        source_type: str,
        raw_content: str,
        source_device: str | None = None,
        source_reference: str | None = None,
        created_at: datetime | None = None,
    ) -> tuple[SourceDocument, bool]:
        if not raw_content.strip():
            raise ValueError("长笔记内容不能为空")
        digest = self.content_hash(raw_content)
        existing = self.get_by_hash(digest)
        if existing:
            return existing, False
        try:
            with session_scope(self.session_factory) as session:
                document = SourceDocument(
                    title=title.strip() or "未命名来源笔记",
                    source_type=source_type,
                    source_device=source_device.strip() if source_device else None,
                    source_reference=source_reference,
                    raw_content=raw_content,
                    content_hash=digest,
                    created_at=created_at or datetime.now().astimezone(),
                    status="imported",
                )
                session.add(document)
                session.flush()
                return document, True
        except IntegrityError:
            existing = self.get_by_hash(digest)
            if existing:
                return existing, False
            raise

    def import_file(
        self, path: Path, *, source_device: str | None = None
    ) -> tuple[SourceDocument, bool]:
        path = path.resolve()
        suffix = path.suffix.lower()
        if suffix == ".rtf":
            raise ValueError("当前版本暂不支持 RTF；请从备忘录导出为 TXT 或 Markdown")
        if suffix not in {".txt", ".md"}:
            raise ValueError("仅支持 .txt 和 .md 文件")
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("文本文件不存在或为空")
        raw = path.read_bytes()
        content = self._decode(raw)
        return self.create(
            title=path.stem,
            source_type="markdown_file" if suffix == ".md" else "text_file",
            raw_content=content,
            source_device=source_device,
            source_reference=str(path),
            created_at=datetime.fromtimestamp(path.stat().st_mtime).astimezone(),
        )

    def list_documents(self) -> list[SourceDocument]:
        with session_scope(self.session_factory) as session:
            return list(
                session.scalars(
                    select(SourceDocument).order_by(SourceDocument.imported_at.desc())
                )
            )

    def get(self, document_id: int) -> SourceDocument | None:
        with session_scope(self.session_factory) as session:
            return session.get(SourceDocument, document_id)

    def get_by_hash(self, digest: str) -> SourceDocument | None:
        with session_scope(self.session_factory) as session:
            return session.scalar(
                select(SourceDocument).where(SourceDocument.content_hash == digest)
            )

    def set_status(self, document_id: int, status: str) -> SourceDocument:
        with session_scope(self.session_factory) as session:
            document = session.get(SourceDocument, document_id)
            if document is None:
                raise LookupError(document_id)
            document.status = status
            session.flush()
            return document

    @staticmethod
    def _decode(raw: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-16", "gb18030"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("无法识别文本文件编码；请转换为 UTF-8 后重试")
